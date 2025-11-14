"""
Debug script to check CSV file structure
"""
import csv
import os

# Get the path to the CSV file
base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
csv_path = os.path.join(base_dir, 'utils', 'countries.csv')

print(f"CSV Path: {csv_path}")
print(f"File exists: {os.path.exists(csv_path)}")
print(f"File size: {os.path.getsize(csv_path)} bytes")
print("="*50)

# Read first few lines raw
print("\nFirst 5 lines (raw):")
with open(csv_path, 'r', encoding='utf-8-sig') as f:
    for i, line in enumerate(f):
        if i < 5:
            print(f"Line {i}: {repr(line)}")
        else:
            break

print("\n" + "="*50)

# Try reading as CSV with comma delimiter
print("\nReading as CSV (comma delimiter):")
with open(csv_path, 'r', encoding='utf-8-sig') as f:
    reader = csv.DictReader(f, delimiter=',')
    print(f"Headers: {reader.fieldnames}")
    for i, row in enumerate(reader):
        if i < 3:
            print(f"Row {i}: {row}")
        else:
            break

print("\n" + "="*50)

# Try reading as CSV with tab delimiter
print("\nReading as CSV (tab delimiter):")
with open(csv_path, 'r', encoding='utf-8-sig') as f:
    reader = csv.DictReader(f, delimiter='\t')
    print(f"Headers: {reader.fieldnames}")
    for i, row in enumerate(reader):
        if i < 3:
            print(f"Row {i}: {row}")
        else:
            break

print("\n" + "="*50)

# Count total lines
with open(csv_path, 'r', encoding='utf-8-sig') as f:
    total_lines = sum(1 for line in f)
    print(f"\nTotal lines in file: {total_lines}")