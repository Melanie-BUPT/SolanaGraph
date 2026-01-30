import pandas as pd
import numpy as np
import os
import shutil
from pathlib import Path


def randomize_csv_values(folder_path):
    """
    Updates CSV files in the specified folder with randomized values.

    Rules:
    - volume: 7-digit number
    - otc: 5-digit number
    - timestamp: left alone
    - index (first column): left alone
    - all others: two digits with two decimal places (10.00 to 99.99)
    """

    folder = Path(folder_path)

    if not folder.exists():
        print(f"Folder {folder_path} does not exist!")
        return

    # Find all CSV files
    csv_files = list(folder.glob("*.csv"))

    if not csv_files:
        print(f"No CSV files found in {folder_path}")
        return

    print(f"Found {len(csv_files)} CSV files to process...")

    for csv_file in csv_files:
        try:
            print(f"Processing: {csv_file.name}")

            # Load the CSV
            df = pd.read_csv(csv_file, index_col=0)

            if df.empty:
                print(f"  Skipping empty file: {csv_file.name}")
                continue

            # Process each column
            for column in df.columns:
                column_lower = column.lower()

                if 'timestamp' in column_lower or 't' == column_lower:
                    # Leave timestamp alone
                    print(f"  Skipping timestamp column: {column}")
                    continue

                elif 'volume' in column_lower or 'v' == column_lower:
                    # 7-digit number (1,000,000 to 9,999,999)
                    df[column] = np.random.randint(1000000, 10000000, size=len(df))
                    print(f"  Randomized volume column: {column}")

                elif 'otc' in column_lower:
                    # 5-digit number (10,000 to 99,999)
                    df[column] = np.random.randint(10000, 100000, size=len(df))
                    print(f"  Randomized OTC column: {column}")

                else:
                    # Two digits with two decimal places (10.00 to 99.99)
                    df[column] = np.round(np.random.uniform(10.00, 99.99, size=len(df)), 2)
                    print(f"  Randomized column: {column}")

            # Save the updated CSV
            df.to_csv(csv_file)
            print(f"  ✓ Updated {csv_file.name}")

        except Exception as e:
            print(f"  ✗ Error processing {csv_file.name}: {e}")

    print("Done!")


def clear_results_folder(results_path):
    """
    Delete all contents of the results folder
    """
    results_folder = Path(results_path)

    if not results_folder.exists():
        print(f"Results folder {results_path} does not exist!")
        return

    print(f"Clearing contents of: {results_path}")

    try:
        # Count items before deletion
        items = list(results_folder.iterdir())
        item_count = len(items)

        if item_count == 0:
            print("  Folder is already empty")
            return

        # Delete all contents
        for item in items:
            if item.is_file():
                item.unlink()
                print(f"  Deleted file: {item.name}")
            elif item.is_dir():
                shutil.rmtree(item)
                print(f"  Deleted folder: {item.name}")

        print(f"  ✓ Successfully cleared {item_count} items from results folder")

    except Exception as e:
        print(f"  ✗ Error clearing results folder: {e}")


if __name__ == "__main__":
    aggs_path = "data/cache/polygon/list_aggs"
    results_path = "data/results"

    # Clear results folder first
    print("=== CLEARING RESULTS FOLDER ===")
    clear_results_folder(results_path)

    # Or run directly:
    print("\n=== RUNNING RANDOMIZATION FOR AGGREGATES ===")
    randomize_csv_values(aggs_path)

    print("\n=== DONE ===")
