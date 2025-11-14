from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone
from base.models import Language
from profiles.models import IssuerProfile


# 2️⃣ Duration Units
class DurationUnit(models.Model):
    unit = models.CharField(max_length=50)
    unit_abbreviation = models.CharField(max_length=10)
    unit_plural_abbreviation = models.CharField(max_length=10)
    language = models.ForeignKey(
        Language, on_delete=models.SET_NULL, null=True, blank=True, related_name="duration_units"
    )
    seconds_in_unit=models.PositiveIntegerField()

    class Meta:
        verbose_name = "Duration Unit"
        verbose_name_plural = "Duration Units"
        ordering = ["unit"]

    def __str__(self):
        return f"{self.unit} ({self.unit_abbreviation})"


# 3️⃣ Course Type
class CourseType(models.Model):
    name = models.CharField(max_length=100)
    language = models.ForeignKey(
        Language, on_delete=models.SET_NULL, null=True, blank=True, related_name="course_types"
    )
    description = models.TextField(null=True, blank=True)

    class Meta:
        verbose_name = "Course Type"
        verbose_name_plural = "Course Types"
        ordering = ["name"]

    def __str__(self):
        return self.name


# 4️⃣ Official Validity Institutions
class OfficialValidityInstitution(models.Model):
    name = models.CharField(max_length=150)
    display_name = models.CharField(max_length=150)
    jurisdiction = models.CharField(max_length=150, null=True, blank=True)
    image = models.ImageField(upload_to="institutions/", null=True, blank=True)

    class Meta:
        verbose_name = "Official Validity Institution"
        verbose_name_plural = "Official Validity Institutions"
        ordering = ["name"]

    def __str__(self):
        return self.display_name or self.name


# 5️⃣ Course
class Course(models.Model):
    # User and Profile links
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="courses", default=None)
    issuer_profile = models.ForeignKey(
        IssuerProfile, on_delete=models.CASCADE, related_name="courses",
        default=None
    )
    
    # Course basic info
    name = models.CharField(max_length=255)
    description = models.TextField(null=True, blank=True)
    duration = models.PositiveIntegerField()
    duration_units = models.ForeignKey(
        DurationUnit, on_delete=models.SET_NULL, null=True, blank=True, related_name="courses"
    )
    course_type = models.ForeignKey(
        CourseType, on_delete=models.SET_NULL, null=True, blank=True, related_name="courses"
    )

    image = models.ImageField(upload_to="courses/images/", null=True, blank=True)
    creation_date = models.DateTimeField(default=timezone.now)

    # Official validity fields
    official_validity = models.BooleanField(default=False)
    official_validity_number = models.CharField(max_length=100, null=True, blank=True)
    official_validity_institution_override_name = models.CharField(max_length=255, null=True, blank=True)
    official_validity_institution_override_image = models.ImageField(
        upload_to="courses/validity_overrides/", null=True, blank=True
    )

    deleted = models.BooleanField(default=False)
    deletion_date = models.DateTimeField(null=True, blank=True)

    class Meta:
        verbose_name = "Course"
        verbose_name_plural = "Courses"
        ordering = ["-creation_date"]

    def __str__(self):
        return self.name


# 6️⃣ Relation: Course ↔ OfficialValidityInstitution
class CourseOfficialValidityInstitutionRel(models.Model):
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="validity_institutions")
    official_validity_institution = models.ForeignKey(
        OfficialValidityInstitution, on_delete=models.CASCADE, related_name="course_relations"
    )

    class Meta:
        verbose_name = "Course–Official Validity Institution Relation"
        verbose_name_plural = "Course–Official Validity Institution Relations"
        unique_together = ("course", "official_validity_institution")

    def __str__(self):
        return f"{self.course.name} ↔ {self.official_validity_institution.name}"


# 7️⃣ Relation: Course ↔ Language
class CourseLanguageRel(models.Model):
    course = models.ForeignKey(Course, on_delete=models.CASCADE, related_name="languages")
    language = models.ForeignKey(Language, on_delete=models.CASCADE, related_name="course_relations")

    class Meta:
        verbose_name = "Course–Language Relation"
        verbose_name_plural = "Course–Language Relations"
        unique_together = ("course", "language")

    def __str__(self):
        return f"{self.course.name} - {self.language.name}"