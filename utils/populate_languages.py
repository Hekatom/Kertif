"""
Script to populate the Language table from languages.csv
Usage: python manage.py shell < utils/populate_languages.py
OR: python utils/populate_languages.py (if configured as standalone)
"""

import os
import sys
import django
import csv

# Setup Django environment (for standalone execution)
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'Kertif.settings')
django.setup()

from base.models import Language


def populate_languages():
    """Populate Language table from languages.csv"""
    
    # Get the path to the CSV file
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    csv_path = os.path.join(base_dir, 'utils', 'languages.csv')
    
    if not os.path.exists(csv_path):
        print(f"Error: CSV file not found at {csv_path}")
        return
    
    print(f"Reading languages from: {csv_path}")
    
    created_count = 0
    updated_count = 0
    error_count = 0
    
    with open(csv_path, 'r', encoding='utf-8-sig') as file:  # utf-8-sig removes BOM
        reader = csv.DictReader(file, delimiter=',')
        
        for row in reader:
            try:
                # Extract data from CSV - strip whitespace from column names
                name = row.get('Name', '').strip()
                english_name = row.get('EnglishName', '').strip()
                iso_639_1 = row.get('ISO-639-1', '').strip()
                
                # Skip empty rows
                if not iso_639_1 or not name:
                    continue
                
                # Create or update language
                language, created = Language.objects.update_or_create(
                    name_iso_639_1=iso_639_1,
                    defaults={
                        'name': name,
                        'english_name': english_name,
                    }
                )
                
                if created:
                    created_count += 1
                    print(f"✓ Created: {english_name} ({iso_639_1}) - {name}")
                else:
                    updated_count += 1
                    print(f"↻ Updated: {english_name} ({iso_639_1}) - {name}")
                    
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
    print(f"Total languages in database: {Language.objects.count()}")
    print("="*50)


if __name__ == '__main__':
    print("Starting language population...")
    print("="*50)
    populate_languages()
    print("\nDone!")