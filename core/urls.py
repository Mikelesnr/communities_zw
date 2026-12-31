from django.urls import path
from core.views import community, privacy
from core.views.profiles import profile_detail
from core.views.auth import account_view, verify_email_view
from core.views.chat import chat_view, channel_messages, mark_read
from core.views.invites import create_invite, invite_view
from core.views.incidents import create_panic_case
from core.views.dashboard import dashboard_view
from core.views.incidents import create_panic_case

urlpatterns = [
    path("", dashboard_view, name="dashboard"),
    path("dashboard/", dashboard_view, name="dashboard-alias"),
    path("chat/", chat_view, name="chat"),
    path("api/channels/<uuid:channel_id>/messages/", channel_messages, name="api-channel-messages"),
    path("api/zones/<uuid:zone_id>/invite/", create_invite, name="api-invite-create"),
    path("invite/<str:code>/", invite_view, name="invite"),
    path("api/communities/", community.create_community, name="api-communities"),
    path("api/zones/<uuid:zone_id>/leave/", community.leave_community, name="api-leave"),
    path("api/channels/<uuid:channel_id>/read/", mark_read, name="api-read"),
    path("account/", account_view, name="account"),
    path("verify/<str:token>/", verify_email_view, name="verify-email"),
    path("api/conversations/<uuid:channel_id>/answer/", privacy.answer_request, name="api-answer"),
    path("api/conversations/<uuid:channel_id>/share/", privacy.share_contact, name="api-share"),
    path("api/profiles/<uuid:profile_id>/", profile_detail, name="api-profile"),
    path("api/people/", community.people, name="api-people"),
    path("api/conversations/", community.create_conversation, name="api-conversations"),
    path("api/zones/<uuid:zone_id>/channels/", community.create_channel, name="api-channels"),
    path("api/zones/<uuid:zone_id>/members/", community.members, name="api-members"),
    path("api/zones/<uuid:zone_id>/members/<uuid:profile_id>/", community.manage_member, name="api-member"),
    path("api/incidents/panic/", create_panic_case, name="api-panic-create"),
]
