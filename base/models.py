from django.db import models


class Language(models.Model):
    name = models.CharField(max_length=100)
    english_name = models.CharField(max_length=100, null=True, blank=True)
    name_iso_639_1 = models.CharField(max_length=2, unique=True)

    class Meta:
        verbose_name = "Language"
        verbose_name_plural = "Languages"
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} ({self.name_iso_639_1})"
    

class Country(models.Model):
    name = models.CharField(max_length=100)
    english_name = models.CharField(max_length=100, null=True, blank=True)
    code = models.CharField(max_length=2, unique=True, help_text="ISO 3166-1 alpha-2 code (e.g., MX, US)")
    phone_code = models.CharField(max_length=10, help_text="International dialing code (e.g., +52, +1)")

    class Meta:
        verbose_name = "Country"
        verbose_name_plural = "Countries"
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} ({self.code})"

    def get_phone_code_display(self):
        """Returns the phone code with + prefix if not already present"""
        if self.phone_code.startswith('+'):
            return self.phone_code
        return f"+{self.phone_code}"


class PhoneNumber(models.Model):
    country = models.ForeignKey(Country, on_delete=models.PROTECT, related_name="phone_numbers")
    phone_number = models.CharField(max_length=20)

    class Meta:
        verbose_name = "Phone Number"
        verbose_name_plural = "Phone Numbers"
        ordering = ["country", "phone_number"]

    def __str__(self):
        return f"{self.country.get_phone_code_display()} {self.phone_number}"

    def get_formatted_number(self):
        """Returns the phone number in international format"""
        return f"{self.country.get_phone_code_display()} {self.phone_number}"

    def get_country_code(self):
        """Returns just the country phone code"""
        return self.country.get_phone_code_display()