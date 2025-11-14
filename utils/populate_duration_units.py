"""
Script to populate the DurationUnit table from duration_units.csv
Usage: python utils/populate_duration_units.py
"""

import os
import sys
import django
import csv

# Setup Django environment (for standalone execution)
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'Kertif.settings')
django.setup()

from courses.models import DurationUnit
from base.models import Language


def populate_duration_units():
    """Populate DurationUnit table from duration_units.csv"""
    
    # Get the path to the CSV file
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    csv_path = os.path.join(base_dir, 'utils', 'duration_units.csv')
    
    if not os.path.exists(csv_path):
        print(f"Error: CSV file not found at {csv_path}")
        return
    
    print(f"Reading duration units from: {csv_path}")
    
    created_count = 0
    updated_count = 0
    error_count = 0
    
    with open(csv_path, 'r', encoding='utf-8-sig') as file:  # utf-8-sig removes BOM
        reader = csv.DictReader(file, delimiter=',')
        
        for row in reader:
            try:
                # Extract data from CSV - strip whitespace
                unit = row.get('unit', '').strip()
                unit_abbreviation = row.get('unit_abbreviation', '').strip()
                unit_plural_abbreviation = row.get('unit_plural_abbreviation', '').strip()
                language_code = row.get('language_code', '').strip()
                seconds_in_unit = row.get('seconds_in_unit', '').strip()
                
                # Skip empty rows
                if not unit or not unit_abbreviation or not unit_plural_abbreviation or not seconds_in_unit:
                    continue
                
                # Convert seconds to integer
                try:
                    seconds_in_unit = int(seconds_in_unit)
                except ValueError:
                    print(f"⚠ Warning: Invalid seconds_in_unit value '{seconds_in_unit}' for {unit}. Skipping.")
                    continue
                
                # Get the Language object
                language = None
                if language_code:
                    try:
                        language = Language.objects.get(name_iso_639_1=language_code)
                    except Language.DoesNotExist:
                        print(f"⚠ Warning: Language with code '{language_code}' not found. Skipping this unit.")
                        continue
                
                # Create or update duration unit (using unit + language as unique identifier)
                duration_unit, created = DurationUnit.objects.update_or_create(
                    unit=unit,
                    language=language,
                    defaults={
                        'unit_abbreviation': unit_abbreviation,
                        'unit_plural_abbreviation': unit_plural_abbreviation,
                        'seconds_in_unit': seconds_in_unit,
                    }
                )
                
                if created:
                    created_count += 1
                    print(f"✓ Created: {unit} ({unit_abbreviation}/{unit_plural_abbreviation}) - {seconds_in_unit:,} seconds - Language: {language_code}")
                else:
                    updated_count += 1
                    print(f"↻ Updated: {unit} ({unit_abbreviation}/{unit_plural_abbreviation}) - {seconds_in_unit:,} seconds - Language: {language_code}")
                    
            except Exception as e:
                error_count += 1
                print(f"✗ Error processing row: {row}")
                print(f"  Error: {str(e)}")
    
    # Summary
    print("\n" + "="*50)
    print("SUMMARY")
    print("="*50)
    print(f"Created: {created_count}")
    print(f"Updated: {updated_count}")
    print(f"Errors: {error_count}")
    print(f"Total duration units in database: {DurationUnit.objects.count()}")
    print("="*50)


if __name__ == '__main__':
    print("Starting duration unit population...")
    print("="*50)
    populate_duration_units()
    print("\nDone!")