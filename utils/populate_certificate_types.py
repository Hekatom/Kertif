"""
Script to populate the CertificateType table from certificate_types.csv
Usage: python utils/populate_certificate_types.py
"""

import os
import sys
import django
import csv

# Setup Django environment (for standalone execution)
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'Kertif.settings')
django.setup()

from certificates.models import CertificateType


def populate_certificate_types():
    """Populate CertificateType table from certificate_types.csv"""
    
    # Get the path to the CSV file
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    csv_path = os.path.join(base_dir, 'utils', 'certificate_types.csv')
    
    if not os.path.exists(csv_path):
        print(f"Error: CSV file not found at {csv_path}")
        return
    
    print(f"Reading certificate types from: {csv_path}")
    
    created_count = 0
    updated_count = 0
    error_count = 0
    
    with open(csv_path, 'r', encoding='utf-8-sig') as file:  # utf-8-sig removes BOM
        reader = csv.DictReader(file, delimiter=',')
        
        for row in reader:
            try:
                # Extract data from CSV - strip whitespace
                name = row.get('name', '').strip()
                slug = row.get('slug', '').strip()
                description = row.get('description', '').strip()
                is_active = row.get('is_active', 'True').strip()
                
                # Skip empty rows
                if not name or not slug:
                    continue
                
                # Convert is_active to boolean
                is_active_bool = is_active.lower() in ('true', '1', 'yes', 't')
                
                # Create or update certificate type
                cert_type, created = CertificateType.objects.update_or_create(
                    slug=slug,
                    defaults={
                        'name': name,
                        'description': description if description else None,
                        'is_active': is_active_bool,
                    }
                )
                
                if created:
                    created_count += 1
                    status = "✓ Created"
                else:
                    updated_count += 1
                    status = "↻ Updated"
                
                active_status = "✓ Active" if cert_type.is_active else "✗ Inactive"
                print(f"{status}: {name} ({slug}) - {active_status}")
                    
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
    print(f"Total certificate types in database: {CertificateType.objects.count()}")
    print(f"Active types: {CertificateType.objects.filter(is_active=True).count()}")
    print("="*50)


if __name__ == '__main__':
    print("Starting certificate type population...")
    print("="*50)
    populate_certificate_types()
    print("\nDone!")