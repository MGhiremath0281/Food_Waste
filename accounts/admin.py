from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import NGOProfile, ProviderProfile, User


@admin.register(User)
class AppUserAdmin(UserAdmin):
    list_display = ("username", "email", "role", "is_active", "is_staff")
    list_filter = ("role", "is_active", "is_staff")
    fieldsets = UserAdmin.fieldsets + (("Role", {"fields": ("role", "phone")}),)
    add_fieldsets = UserAdmin.add_fieldsets + (("Role", {"fields": ("role", "phone")}),)


admin.site.register(ProviderProfile)
admin.site.register(NGOProfile)
