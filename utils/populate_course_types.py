"""
Script to populate the CourseType table from course_types.csv
Usage: python utils/populate_course_types.py
"""

import os
import sys
import django
import csv

# Setup Django environment (for standalone execution)
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'Kertif.settings')
django.setup()

from courses.models import CourseType
from base.models import Language


def populate_course_types():
    """Populate CourseType table from course_types.csv"""
    
    # Get the path to the CSV file
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    csv_path = os.path.join(base_dir, 'utils', 'course_types.csv')
    
    if not os.path.exists(csv_path):
        print(f"Error: CSV file not found at {csv_path}")
        return
    
    print(f"Reading course types from: {csv_path}")
    
    created_count = 0
    updated_count = 0
    error_count = 0
    
    with open(csv_path, 'r', encoding='utf-8-sig') as file:  # utf-8-sig removes BOM
        reader = csv.DictReader(file, delimiter=',')
        
        for row in reader:
            try:
                # Extract data from CSV - strip whitespace
                name = row.get('name', '').strip()
                language_code = row.get('language_code', '').strip()
                description = row.get('description', '').strip()
                
                # Skip empty rows
                if not name:
                    continue
                
                # Get the Language object
                language = None
                if language_code:
                    try:
                        language = Language.objects.get(name_iso_639_1=language_code)
                    except Language.DoesNotExist:
                        print(f"⚠ Warning: Language with code '{language_code}' not found. Skipping '{name}'.")
                        continue
                
                # Create or update course type (using name + language as unique identifier)
                course_type, created = CourseType.objects.update_or_create(
                    name=name,
                    language=language,
                    defaults={
                        'description': description if description else None,
                    }
                )
                
                if created:
                    created_count += 1
                    print(f"✓ Created: {name} - Language: {language_code}")
                else:
                    updated_count += 1
                    print(f"↻ Updated: {name} - Language: {language_code}")
                    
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
    print(f"Total course types in database: {CourseType.objects.count()}")
    print("="*50)


if __name__ == '__main__':
    print("Starting course type population...")
    print("="*50)
    populate_course_types()
    print("\nDone!")