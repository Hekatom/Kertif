"""
Script to populate the CertificateStatus table from certificate_statuses.csv
Usage: python utils/populate_certificate_statuses.py
"""

import os
import sys
import django
import csv

# Setup Django environment (for standalone execution)
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'Kertif.settings')
django.setup()

from certificates.models import CertificateStatus


def populate_certificate_statuses():
    """Populate CertificateStatus table from certificate_statuses.csv"""
    
    # Get the path to the CSV file
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    csv_path = os.path.join(base_dir, 'utils', 'certificate_statuses.csv')
    
    if not os.path.exists(csv_path):
        print(f"Error: CSV file not found at {csv_path}")
        return
    
    print(f"Reading certificate statuses from: {csv_path}")
    
    created_count = 0
    updated_count = 0
    error_count = 0
    
    # Get list of valid statuses from CSV
    valid_statuses = set()
    
    with open(csv_path, 'r', encoding='utf-8-sig') as file:  # utf-8-sig removes BOM
        reader = csv.DictReader(file, delimiter=',')
        
        for row in reader:
            try:
                # Extract data from CSV - strip whitespace
                name = row.get('name', '').strip()
                
                # Skip empty rows
                if not name:
                    continue
                
                valid_statuses.add(name)
                
                # Create or update certificate status
                status, created = CertificateStatus.objects.get_or_create(
                    name=name
                )
                
                if created:
                    created_count += 1
                    print(f"✓ Created: {name}")
                else:
                    updated_count += 1
                    print(f"↻ Already exists: {name}")
                    
            except Exception as e:
                error_count += 1
                print(f"✗ Error processing row: {row}")
                print(f"  Error: {str(e)}")
    
    # Delete statuses that are not in the CSV (cleanup old ones)
    deleted_statuses = CertificateStatus.objects.exclude(name__in=valid_statuses)
    deleted_count = deleted_statuses.count()
    
    if deleted_count > 0:
        print(f"\n🗑️  Deleting {deleted_count} obsolete status(es):")
        for status in deleted_statuses:
            print(f"   ✗ Deleted: {status.name}")
        deleted_statuses.delete()
    
    # Summary
    print("\n" + "="*50)
    print("SUMMARY")
    print("="*50)
    print(f"Created: {created_count}")
    print(f"Updated: {updated_count}")
    print(f"Deleted: {deleted_count}")
    print(f"Errors: {error_count}")
    print(f"Total certificate statuses in database: {CertificateStatus.objects.count()}")
    print("="*50)


if __name__ == '__main__':
    print("Starting certificate status population...")
    print("="*50)
    populate_certificate_statuses()
    print("\nDone!")