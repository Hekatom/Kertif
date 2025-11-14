"""
Script to populate the Country table from countries.csv
Usage: python manage.py shell < utils/populate_countries.py
OR: python utils/populate_countries.py (if configured as standalone)
"""

import os
import sys
import django
import csv

# Setup Django environment (for standalone execution)
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'Kertif.settings')
django.setup()

from base.models import Country


def populate_countries():
    """Populate Country table from countries.csv"""
    
    # Get the path to the CSV file
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    csv_path = os.path.join(base_dir, 'utils', 'countries.csv')
    
    if not os.path.exists(csv_path):
        print(f"Error: CSV file not found at {csv_path}")
        return
    
    print(f"Reading countries from: {csv_path}")
    
    created_count = 0
    updated_count = 0
    error_count = 0
    
    with open(csv_path, 'r', encoding='utf-8-sig') as file:  # utf-8-sig removes BOM
        reader = csv.DictReader(file, delimiter=',')
        
        for row in reader:
            try:
                # Extract data from CSV - strip whitespace from column names
                local_name = row.get('local_name', '').strip()
                english_name = row.get('english_name', '').strip()
                code_2_digit = row.get('code_2_digit', '').strip()
                phone_code = row.get('phone_code', '').strip()
                
                # Skip empty rows
                if not code_2_digit or not phone_code:
                    continue
                
                # Format phone code (add + if not present)
                if not phone_code.startswith('+'):
                    phone_code = f'+{phone_code}'
                
                # Create or update country
                country, created = Country.objects.update_or_create(
                    code=code_2_digit,
                    defaults={
                        'name': local_name,
                        'english_name': english_name,
                        'phone_code': phone_code,
                    }
                )
                
                if created:
                    created_count += 1
                    print(f"✓ Created: {english_name} ({code_2_digit}) - {phone_code}")
                else:
                    updated_count += 1
                    print(f"↻ Updated: {english_name} ({code_2_digit}) - {phone_code}")
                    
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
    print(f"Total countries in database: {Country.objects.count()}")
    print("="*50)


if __name__ == '__main__':
    print("Starting country population...")
    print("="*50)
    populate_countries()
    print("\nDone!")