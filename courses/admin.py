from django.contrib import admin
from .models import (
    DurationUnit,
    CourseType,
    OfficialValidityInstitution,
    Course,
    CourseOfficialValidityInstitutionRel,
    CourseLanguageRel,
)

@admin.register(DurationUnit)
class DurationUnitAdmin(admin.ModelAdmin):
    list_display = ("unit", "unit_abbreviation", "unit_plural_abbreviation", "language","seconds_in_unit")
    search_fields = ("unit", "unit_abbreviation", "unit_plural_abbreviation", "language__name","seconds_in_unit")
    autocomplete_fields = ("language",)

@admin.register(CourseType)
class CourseTypeAdmin(admin.ModelAdmin):
    list_display = ("name", "description", "language")
    search_fields = ("name", "description","language__name")
    autocomplete_fields = ("language",)

@admin.register(OfficialValidityInstitution)
class OfficialValidityInstitutionAdmin(admin.ModelAdmin):
    list_display = ("name", "display_name", "jurisdiction")
    search_fields = ("name", "display_name", "jurisdiction")

class CourseLanguageInline(admin.TabularInline):
    model = CourseLanguageRel
    extra = 1
    autocomplete_fields = ("language",)

class CourseOfficialValidityInline(admin.TabularInline):
    model = CourseOfficialValidityInstitutionRel
    extra = 1
    autocomplete_fields = ("official_validity_institution",)

@admin.register(Course)
class CourseAdmin(admin.ModelAdmin):
    list_display = (
        "name", "user", "issuer_profile",
        "duration", "duration_units",
        "course_type",
        "official_validity",
        "official_validity_number",
        "creation_date",
        "deleted",
        "deletion_date",
    )
    search_fields = ("name", "description", "user__username", "issuer_profile__name")
    list_filter = ("official_validity", "course_type", "duration_units", "creation_date", "deleted")
    autocomplete_fields = ("user", "issuer_profile", "duration_units", "course_type")
    inlines = [CourseLanguageInline, CourseOfficialValidityInline]

@admin.register(CourseOfficialValidityInstitutionRel)
class CourseOfficialValidityInstitutionRelAdmin(admin.ModelAdmin):
    list_display = ("course", "official_validity_institution")
    search_fields = ("course__name", "official_validity_institution__name")
    autocomplete_fields = ("course", "official_validity_institution")

@admin.register(CourseLanguageRel)
class CourseLanguageRelAdmin(admin.ModelAdmin):
    list_display = ("course", "language")
    search_fields = ("course__name", "language__name")
    autocomplete_fields = ("course", "language")
