import io
import os
import re
import uuid
from datetime import timedelta
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from channels.db import database_sync_to_async
from channels.routing import URLRouter
from channels.testing import WebsocketCommunicator
from django.contrib.auth.models import AnonymousUser, User
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from PIL import Image

from core.models import Channel, Message, Profile, Zone, ZoneMembership
from core.routing import websocket_urlpatterns
from core.services.avatars import AvatarError, compress, save_avatar
from core.services.chat import change_message, channels_for, post_message
from core.services.incidents import IncidentConflictError, create_or_get_panic_incident


class DashboardTests(TestCase):
    def test_superuser_without_profile_gets_inertia_page(self):
        self.client.force_login(User.objects.create_superuser("root", password="x"))

        response = self.client.get("/")

        self.assertContains(response, 'id="app"')
        self.assertContains(response, '"component": "Dashboard"')


class PanicServiceTests(TestCase):
    def setUp(self):
        self.profile = Profile.objects.create(user=User.objects.create_user("tariro"))
        self.zone = Zone.objects.create(name="Highlands", slug="highlands")
        ZoneMembership.objects.create(
            profile=self.profile, zone=self.zone, status="approved"
        )

    def trigger(self, key):
        return create_or_get_panic_incident(
            profile=self.profile, zone=self.zone, idempotency_key=key
        )

    def test_same_key_replays_the_incident(self):
        key = uuid.uuid4()
        first, _ = self.trigger(key)

        again, created = self.trigger(key)

        self.assertFalse(created)
        self.assertEqual(first, again)

    def test_second_active_panic_is_a_conflict(self):
        self.trigger(uuid.uuid4())

        with self.assertRaises(IncidentConflictError):
            self.trigger(uuid.uuid4())


class ChatTests(TransactionTestCase):
    def setUp(self):
        self.user = User.objects.create_user("rudo")
        self.profile = Profile.objects.create(user=self.user)
        self.zone = Zone.objects.create(name="Borrowdale", slug="borrowdale")
        self.membership = ZoneMembership.objects.create(
            profile=self.profile, zone=self.zone, status="approved"
        )
        self.general = Channel.objects.create(zone=self.zone, name="general", slug="general")
        self.emergency = Channel.objects.create(
            zone=self.zone, name="emergency", slug="emergency", is_emergency=True
        )

    def socket(self, user):
        app = URLRouter(websocket_urlpatterns)
        communicator = WebsocketCommunicator(app, f"/ws/channels/{self.general.id}/")
        communicator.scope["user"] = user
        return communicator

    async def test_member_message_is_saved_and_broadcast(self):
        socket = self.socket(self.user)
        connected, _ = await socket.connect()
        self.assertTrue(connected)

        await socket.send_json_to({"body": " hello "})

        self.assertEqual((await socket.receive_json_from())["body"], "hello")
        self.assertEqual(await Message.objects.acount(), 1)
        await socket.disconnect()

    async def test_anonymous_socket_is_refused(self):
        connected, _ = await self.socket(AnonymousUser()).connect()

        self.assertFalse(connected)

    def test_responder_sees_only_the_emergency_channel(self):
        self.membership.zone_role = "responder_link"
        self.membership.save()

        self.assertEqual(list(channels_for(self.profile)), [self.emergency])

    def test_panic_is_posted_to_the_emergency_channel(self):
        create_or_get_panic_incident(
            profile=self.profile, zone=self.zone, idempotency_key=uuid.uuid4()
        )

        self.assertEqual(Message.objects.get().channel, self.emergency)

    def test_invite_does_not_readmit_a_removed_member(self):
        self.zone.invite_code = "abc"
        self.zone.invite_expires_at = timezone.now() + timedelta(days=1)
        self.zone.save()
        self.membership.status = "removed"
        self.membership.save()
        self.client.force_login(self.user)

        self.assertEqual(self.client.post("/invite/abc/").status_code, 404)


class CommunityTests(TestCase):
    def setUp(self):
        self.zone = Zone.objects.create(name="Avondale", slug="avondale")
        self.admin = self.join("chipo", "community_admin")
        self.member = self.join("farai", "member")
        self.client.force_login(self.admin.user)

    def join(self, name, role):
        user = User.objects.create_user(name, f"{name}@example.com")
        profile = Profile.objects.create(user=user, verified_email=user.email)
        ZoneMembership.objects.create(profile=profile, zone=self.zone, zone_role=role, status="approved")
        return profile

    def post(self, url, data):
        return self.client.post(url, data, content_type="application/json")

    def test_dm_is_private_and_not_duplicated(self):
        outsider = self.join("nyasha", "member")

        first = self.post("/api/conversations/", {"member_ids": [str(self.member.id)]})
        again = self.post("/api/conversations/", {"member_ids": [str(self.member.id)]})

        self.assertEqual(first.json()["id"], again.json()["id"])
        self.assertFalse(channels_for(outsider).filter(id=first.json()["id"]).exists())

    def test_removed_member_loses_the_community(self):
        Channel.objects.create(zone=self.zone, name="general", slug="general")

        self.post(f"/api/zones/{self.zone.id}/members/{self.member.id}/", {"action": "remove"})

        self.assertFalse(channels_for(self.member).exists())

    def test_ordinary_member_cannot_add_channels(self):
        self.client.force_login(self.member.user)

        response = self.post(f"/api/zones/{self.zone.id}/channels/", {"name": "x"})

        self.assertEqual(response.status_code, 404)


class MessageActionTests(TestCase):
    def setUp(self):
        self.author = Profile.objects.create(user=User.objects.create_user("kuda"))
        self.other = Profile.objects.create(user=User.objects.create_user("sekai"))
        zone = Zone.objects.create(name="Mabelreign", slug="mabelreign")
        self.channel = Channel.objects.create(zone=zone, name="general", slug="general")
        self.message = Message.objects.create(channel=self.channel, author=self.author, body="hi")

    def test_only_the_author_can_edit(self):
        change_message(self.channel, self.other, "edit", self.message.id, "changed")

        self.message.refresh_from_db()
        self.assertEqual(self.message.body, "hi")

    def test_emergency_messages_cannot_be_deleted(self):
        self.channel.is_emergency = True

        change_message(self.channel, self.author, "delete", self.message.id, "")

        self.assertEqual(Message.objects.count(), 1)

    def test_creator_becomes_community_admin(self):
        self.author.user.email = self.author.verified_email = "kuda@example.com"
        self.author.user.save()
        self.author.save()
        self.client.force_login(self.author.user)

        response = self.client.post(
            "/api/communities/", {"name": "Greendale"}, content_type="application/json"
        )

        membership = ZoneMembership.objects.get(zone_id=response.json()["id"])
        self.assertEqual(membership.zone_role, "community_admin")


class UnreadTests(TestCase):
    def test_marking_a_channel_read_clears_its_count(self):
        me = Profile.objects.create(user=User.objects.create_user("anesu"))
        other = Profile.objects.create(user=User.objects.create_user("tino"))
        zone = Zone.objects.create(name="Hatfield", slug="hatfield")
        ZoneMembership.objects.create(profile=me, zone=zone, status="approved")
        channel = Channel.objects.create(zone=zone, name="general", slug="general")
        Message.objects.create(channel=channel, author=other, body="hi")
        self.client.force_login(me.user)

        def count():
            page = self.client.get("/chat/", HTTP_X_INERTIA="true", HTTP_X_INERTIA_VERSION="1.0")
            return page.json()["props"]["communities"][0]["channels"][0]["unread"]

        self.assertEqual(count(), 1)
        self.client.post(f"/api/channels/{channel.id}/read/")
        self.assertEqual(count(), 0)


class PrivacyTests(TestCase):
    def setUp(self):
        zone = Zone.objects.create(name="Waterfalls", slug="waterfalls")
        self.a, self.b = [
            Profile.objects.create(user=User.objects.create_user(n, f"{n}@example.com", "x"))
            for n in ("ruva", "simba")
        ]
        for p in (self.a, self.b):
            p.verified_email = p.user.email
            p.save()
            ZoneMembership.objects.create(profile=p, zone=zone, status="approved")

    def test_request_must_be_accepted_and_contacts_stay_private(self):
        self.client.force_login(self.a.user)
        chat = self.client.post(
            "/api/conversations/", {"member_ids": [str(self.b.id)]}, content_type="application/json"
        ).json()

        self.assertTrue(chat["pending"])
        self.assertFalse(channels_for(self.a).filter(id=chat["id"]).exists())
        page = self.client.get("/chat/", HTTP_X_INERTIA="true", HTTP_X_INERTIA_VERSION="1.0")
        self.assertNotContains(page, "simba@example.com")

    def test_can_sign_in_with_email(self):
        response = self.client.post(
            "/accounts/login/", {"username": "RUVA@example.com", "password": "x"}
        )

        self.assertRedirects(response, "/chat/", fetch_redirect_response=False)


class VerificationTests(TestCase):
    def test_link_from_email_verifies_the_account(self):
        self.client.post(
            "/accounts/register/",
            {
                "first_name": "Nyari",
                "last_name": "Moyo",
                "username": "nyari",
                "email": "nyari@example.com",
                "password1": "Str0ng-pass!9",
                "password2": "Str0ng-pass!9",
            },
        )
        link = re.search(r"/verify/\S+/", mail.outbox[0].body).group()

        self.client.post(link)

        self.assertEqual(Profile.objects.get().verified_email, "nyari@example.com")
        self.assertEqual(User.objects.get().last_name, "Moyo")

    def test_sixth_bad_password_is_locked_out(self):
        for _ in range(6):
            response = self.client.post("/accounts/login/", {"username": "x", "password": "y"})

        self.assertContains(response, "Too many attempts")


class AvatarTests(TestCase):
    def test_upload_is_shrunk_to_a_small_webp(self):
        source = io.BytesIO()
        Image.new("RGB", (2000, 1000), "red").save(source, "JPEG")

        result = Image.open(io.BytesIO(compress(SimpleUploadedFile("a.jpg", source.getvalue()))))

        self.assertEqual((result.format, result.size), ("WEBP", (256, 256)))

    def test_non_images_are_rejected(self):
        with self.assertRaises(AvatarError):
            compress(SimpleUploadedFile("a.jpg", b"not an image"))

    def test_noisy_image_still_fits_under_50kb(self):
        source = io.BytesIO()
        Image.frombytes("RGB", (600, 600), os.urandom(600 * 600 * 3)).save(source, "PNG")

        data = compress(SimpleUploadedFile("noise.png", source.getvalue()))

        self.assertLess(len(data), 50 * 1024)

    @override_settings(SUPABASE_URL="https://x.supabase.co", SUPABASE_SERVICE_ROLE_KEY="k")
    @patch("core.services.avatars._request")
    def test_replacing_a_picture_deletes_the_old_file(self, request):
        profile = Profile.objects.create(
            user=User.objects.create_user("pic"), avatar_path="old.webp"
        )
        source = io.BytesIO()
        Image.new("RGB", (50, 50)).save(source, "PNG")

        save_avatar(profile, SimpleUploadedFile("a.png", source.getvalue()))

        request.assert_any_call("DELETE", "old.webp")


class ProfileViewTests(TestCase):
    def setUp(self):
        zone = Zone.objects.create(name="Marlborough", slug="marlborough")
        self.me, self.them = [
            Profile.objects.create(
                user=User.objects.create_user(n, f"{n}@example.com", first_name="Secret"),
                phone_number="+263 77 000 0000",
            )
            for n in ("viewer", "target")
        ]
        for p in (self.me, self.them):
            ZoneMembership.objects.create(profile=p, zone=zone, status="approved")
        self.client.force_login(self.me.user)

    def test_contact_details_and_real_name_stay_hidden(self):
        response = self.client.get(f"/api/profiles/{self.them.id}/")

        self.assertEqual(response.json()["username"], "target")
        for secret in ("target@example.com", "77 000", "Secret"):
            self.assertNotContains(response, secret)

    def test_strangers_cannot_view_a_profile(self):
        ZoneMembership.objects.filter(profile=self.me).delete()

        self.assertEqual(self.client.get(f"/api/profiles/{self.them.id}/").status_code, 404)


class UserSocketTests(TransactionTestCase):
    async def test_a_new_message_notifies_the_other_person(self):
        profiles = []
        for name in ("sender", "receiver"):
            user = await User.objects.acreate(username=name)
            profiles.append(await Profile.objects.acreate(user=user))
        chat = await Channel.objects.acreate(slug="dm")
        await chat.members.aadd(*profiles)
        socket = WebsocketCommunicator(URLRouter(websocket_urlpatterns), "/ws/user/")
        socket.scope["user"] = profiles[1].user
        connected, _ = await socket.connect()
        self.assertTrue(connected)

        await database_sync_to_async(post_message)(chat, profiles[0], "hi")

        self.assertEqual((await socket.receive_json_from())["from"], "sender")
        await socket.disconnect()


@override_settings(B2_ENDPOINT="https://s3.us-west-004.backblazeb2.com", B2_BUCKET="b",
                   B2_KEY_ID="k", B2_APPLICATION_KEY="s", STORED_ATTACHMENTS=True)
class AttachmentTests(TestCase):
    def setUp(self):
        zone = Zone.objects.create(name="Highfield", slug="highfield")
        self.me = Profile.objects.create(user=User.objects.create_user("filer"))
        ZoneMembership.objects.create(profile=self.me, zone=zone, status="approved")
        self.channel = Channel.objects.create(zone=zone, name="general", slug="general")
        self.client.force_login(self.me.user)

    def upload(self, name, data):
        url = f"/api/channels/{self.channel.id}/files/"
        return self.client.post(url, {"file": SimpleUploadedFile(name, data)})

    @patch("core.services.attachments._client")
    def test_members_can_share_but_outsiders_cannot_download(self, client):
        client.return_value.generate_presigned_url.return_value = "https://signed.example/x"
        self.assertEqual(self.upload("notes.pdf", b"%PDF-1.4").status_code, 201)
        url = f"/api/messages/{Message.objects.get().id}/file/"

        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(Profile.objects.create(
            user=User.objects.create_user("outsider")).user)
        self.assertEqual(self.client.get(url).status_code, 404)

    def test_other_file_types_are_refused(self):
        self.assertEqual(self.upload("run.exe", b"MZ").status_code, 400)


class SignalTests(TransactionTestCase):
    async def open(self, profile):
        socket = WebsocketCommunicator(URLRouter(websocket_urlpatterns), "/ws/user/")
        socket.scope["user"] = profile.user
        await socket.connect()
        return socket

    async def test_file_signals_only_travel_within_an_accepted_dm(self):
        a, b = [
            await Profile.objects.acreate(user=await User.objects.acreate(username=n))
            for n in ("one", "two")
        ]
        chat = await Channel.objects.acreate(slug="p2p")
        await chat.members.aadd(a, b)
        sender, receiver = await self.open(a), await self.open(b)
        message = {"chat_id": str(chat.id), "signal": {"kind": "offer-file", "id": "1"}}

        await sender.send_json_to(message)
        self.assertEqual((await receiver.receive_json_from())["signal"]["id"], "1")

        chat.requested_by = a
        await chat.asave()
        await sender.send_json_to(message)
        self.assertTrue(await receiver.receive_nothing())
        await sender.disconnect()
        await receiver.disconnect()


@override_settings(GOOGLE_CLIENT_ID="id", GOOGLE_CLIENT_SECRET="secret")
class CallTests(TestCase):
    def setUp(self):
        zone = Zone.objects.create(name="Kuwadzana", slug="kuwadzana")
        me = Profile.objects.create(user=User.objects.create_user("caller"))
        ZoneMembership.objects.create(profile=me, zone=zone, status="approved")
        self.channel = Channel.objects.create(zone=zone, name="general", slug="general")
        self.client.force_login(me.user)

    @patch("core.views.calls.create_meeting", return_value="https://meet.google.com/abc")
    def test_link_is_posted_after_google_consent(self, create):
        start = self.client.post(f"/meet/start/{self.channel.id}/")
        state = parse_qs(urlparse(start["Location"]).query)["state"][0]

        self.client.get("/meet/callback/", {"state": state, "code": "c"})

        self.assertIn("meet.google.com/abc", Message.objects.get().body)

    def test_a_forged_callback_is_refused(self):
        response = self.client.get("/meet/callback/", {"state": "x", "code": "c"})

        self.assertEqual(response.status_code, 404)


class ChatHttpFallbackTests(TestCase):
    def setUp(self):
        zone = Zone.objects.create(name="Glen View", slug="glen-view")
        self.me = Profile.objects.create(user=User.objects.create_user("tendai"))
        self.other = Profile.objects.create(user=User.objects.create_user("tatenda"))
        ZoneMembership.objects.create(profile=self.me, zone=zone, status="approved")
        ZoneMembership.objects.create(profile=self.other, zone=zone, status="approved")
        self.channel = Channel.objects.create(zone=zone, name="general", slug="general")
        self.client.force_login(self.me.user)

    def test_http_send_edit_react_and_delete(self):
        url = f"/api/channels/{self.channel.id}/messages/"
        res = self.client.post(url, {"body": " hello "}, content_type="application/json")
        self.assertEqual(res.status_code, 201)
        msg_id = res.json()["message"]["id"]
        self.assertEqual(res.json()["message"]["body"], "hello")

        action_url = f"/api/channels/{self.channel.id}/messages/{msg_id}/"
        self.assertEqual(
            self.client.post(
                action_url, {"action": "edit", "body": "updated"}, content_type="application/json"
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.post(
                action_url, {"action": "react", "body": "👍"}, content_type="application/json"
            ).status_code,
            200,
        )
        listed = self.client.get(url).json()["messages"]
        self.assertEqual(listed[0]["body"], "updated")
        self.assertTrue(listed[0]["edited"])
        self.assertEqual(listed[0]["reactions"], {"👍": ["tendai"]})

        self.assertEqual(
            self.client.post(
                action_url, {"action": "delete"}, content_type="application/json"
            ).status_code,
            200,
        )
        self.assertEqual(self.client.get(url).json()["messages"], [])

    def test_http_send_rejects_empty_and_non_members(self):
        url = f"/api/channels/{self.channel.id}/messages/"
        self.assertEqual(
            self.client.post(url, {"body": "   "}, content_type="application/json").status_code,
            400,
        )
        outsider = Profile.objects.create(user=User.objects.create_user("outsider"))
        self.client.force_login(outsider.user)
        self.assertEqual(
            self.client.post(url, {"body": "hi"}, content_type="application/json").status_code,
            404,
        )
