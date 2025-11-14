"""
Script to populate the PaymentStatus table from payment_statuses.csv
Usage: python utils/populate_payment_statuses.py
"""

import os
import sys
import django
import csv

# Setup Django environment (for standalone execution)
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'Kertif.settings')
django.setup()

from payments.models import PaymentStatus


def populate_payment_statuses():
    """Populate PaymentStatus table from payment_statuses.csv"""
    
    # Get the path to the CSV file
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    csv_path = os.path.join(base_dir, 'utils', 'payment_statuses.csv')
    
    if not os.path.exists(csv_path):
        print(f"Error: CSV file not found at {csv_path}")
        return
    
    print(f"Reading payment statuses from: {csv_path}")
    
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
                
                # Skip empty rows
                if not name or not slug:
                    continue
                
                # Create or update payment status
                payment_status, created = PaymentStatus.objects.update_or_create(
                    slug=slug,
                    defaults={
                        'name': name,
                        'description': description if description else None,
                    }
                )
                
                if created:
                    created_count += 1
                    print(f"✓ Created: {name} ({slug})")
                else:
                    updated_count += 1
                    print(f"↻ Updated: {name} ({slug})")
                    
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
    print(f"Total payment statuses in database: {PaymentStatus.objects.count()}")
    print("="*50)


if __name__ == '__main__':
    print("Starting payment status population...")
    print("="*50)
    populate_payment_statuses()
    print("\nDone!")