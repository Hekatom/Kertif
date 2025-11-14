from django.contrib import admin
from .models import Language, Country, PhoneNumber

@admin.register(Language)
class LanguageAdmin(admin.ModelAdmin):
    list_display = ("name", "english_name", "name_iso_639_1")
    search_fields = ("name", "english_name", "name_iso_639_1")
    ordering = ("name",)

@admin.register(Country)
class CountryAdmin(admin.ModelAdmin):
    list_display = ("name", "english_name", "code", "phone_code")
    search_fields = ("name", "english_name", "code", "phone_code")
    ordering = ("name",)

@admin.register(PhoneNumber)
class PhoneNumberAdmin(admin.ModelAdmin):
    list_display = ("country", "phone_number")
    search_fields = ("phone_number", "country__name", "country__code")
    list_filter = ("country",)
    autocomplete_fields = ("country",)
