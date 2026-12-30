import uuid
from datetime import timedelta

from channels.routing import URLRouter
from channels.testing import WebsocketCommunicator
from django.contrib.auth.models import AnonymousUser, User
from django.test import TestCase, TransactionTestCase
from django.utils import timezone

from core.models import Channel, Message, Profile, Zone, ZoneMembership
from core.routing import websocket_urlpatterns
from core.services.chat import change_message, channels_for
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
        profile = Profile.objects.create(user=User.objects.create_user(name))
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
