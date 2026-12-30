from django.contrib import admin

from core.models import Block, Channel, Profile, Zone, ZoneMembership


@admin.register(Zone)
class ZoneAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "is_active")
    prepopulated_fields = {"slug": ("name",)}

    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if not change:
            # Every new neighbourhood server starts with these two channels.
            Channel.objects.create(zone=obj, name="general", slug="general")
            Channel.objects.create(zone=obj, name="emergency", slug="emergency", is_emergency=True)


@admin.register(Channel)
class ChannelAdmin(admin.ModelAdmin):
    list_display = ("name", "zone", "is_emergency")
    prepopulated_fields = {"slug": ("name",)}
    exclude = ("matrix_room_id",)


@admin.register(ZoneMembership)
class ZoneMembershipAdmin(admin.ModelAdmin):
    list_display = ("profile", "zone", "zone_role", "status")
    list_filter = ("status", "zone")


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "role", "is_verified")

admin.site.register(Block)
