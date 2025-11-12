import pandas as pd
import sys
import os
from pathlib import Path


proj_lib_path = "/home/qzp519/anaconda3/envs/geoml/share/proj"
if os.path.exists(proj_lib_path):
    os.environ['PROJ_LIB'] = proj_lib_path
else:
    print(f"Warning: PROJ_LIB path not found at {proj_lib_path}")
import geopandas as gpd

# ------------------------------------

# Define Project Paths
try:
    PROJECT_ROOT = Path(__file__).resolve().parent.parent
except NameError:
    PROJECT_ROOT = Path(".").resolve()

RAW_DATA_DIR = PROJECT_ROOT / "data" / "raw"
PROCESSED_DATA_DIR = PROJECT_ROOT / "data" / "processed"
GVA_DATA_FOLDER = RAW_DATA_DIR / "gva"


def find_header_row(file_path, sheet_name, keywords, max_rows=15):
    """
    Scans the first 'max_rows' to find the header row.
    Uses a robust, exact, stripped match.
    """
    df_no_header = pd.read_excel(file_path, sheet_name=sheet_name, header=None)
    for i in range(max_rows):
        row_values = df_no_header.iloc[i].values

        # Check if any of our keywords are an *exact match* after stripping whitespace
        for keyword in keywords:
            if any(keyword == str(val).strip() for val in row_values if val is not None):
                return i  # Return the 0-based index

    return None  # Header not found


def load_clean_gva_data() -> pd.DataFrame:
    """
    Loads and cleans all regional GVA Excel files.
    """

    print("Loading and cleaning GVA data...")
    gva_files = list(GVA_DATA_FOLDER.glob("regionalgrossvalueadded*.xlsx"))
    if not gva_files:
        print(f"Error: No GVA files found in {GVA_DATA_FOLDER}")
        sys.exit(1)

    all_gva_dfs = []

    header_keywords = ['SIC07', 'Industry', 'ITL / LA code', 'ITL code', 'Area name', 'LA name']
    possible_code_cols = ['ITL / LA code', 'ITL code', 'LA code']
    possible_industry_cols = ['SIC07', 'Industry']
    possible_name_cols = ['Area name', 'LA name']

    for file_path in gva_files:
        try:
            # Find the header row
            header_index = find_header_row(file_path,
                                           sheet_name="Table 3",
                                           keywords=header_keywords)
            if header_index is None:
                print(f"Warning: Could not find any header keyword in {file_path.name}. Skipping.")
                continue

            # Re-load the file
            df = pd.read_excel(file_path, sheet_name="Table 3", header=header_index)

            # Clean column names
            df.columns = df.columns.str.strip()

            # Find the 'Industry' column
            industry_col = None
            for col in possible_industry_cols:
                if col in df.columns:
                    industry_col = col
                    break
            if industry_col is None:
                print(f"Warning: Could not find Industry/SIC07 column in {file_path.name}. Skipping.")
                continue

            # Filter for 'Total' row
            df_total = df[df[industry_col].str.strip() == 'Total'].copy()
            if df_total.empty:
                print(f"Warning: Found header but no 'Total' row in {file_path.name}. Skipping.")
                continue

            # Find the 'Code' column
            code_col = None
            for col in possible_code_cols:
                if col in df.columns:
                    code_col = col
                    break
            if code_col is None:
                print(f"Warning: Could not find LA Code column in {file_path.name}. Skipping.")
                continue

            # Find the 'Name' column
            name_col = None
            for col in possible_name_cols:
                if col in df.columns:
                    name_col = col
                    break
            if name_col is None:
                print(f"Warning: Could not find Area name/LA name column in {file_path.name}. Skipping.")
                continue

            # Get all year columns
            year_cols = [col for col in df_total.columns if isinstance(col, int) and col >= 1998]
            if not year_cols:
                year_cols = [col for col in df_total.columns if str(col).isdigit() and int(col) >= 1998]
            if not year_cols:
                print(f"Warning: Could not find any year columns in {file_path.name}. Skipping.")
                continue

            # Select and Melt
            id_cols = [code_col, name_col]
            df_to_melt = df_total[id_cols + year_cols]
            df_long = df_to_melt.melt(
                id_vars=id_cols,
                value_vars=year_cols,
                var_name='Year',
                value_name='GVA'
            )

            # Rename
            df_long = df_long.rename(columns={
                code_col: 'LAD_CODE',
                name_col: 'LAD_NAME'
            })
            all_gva_dfs.append(df_long)

        except Exception as e:
            print(f"Warning: Could not process {file_path.name}. Error: {e}")

    if not all_gva_dfs:
        print("Error: No GVA dataframes were successfully loaded. Stopping.")
        sys.exit(1)

    final_gva_df = pd.concat(all_gva_dfs, ignore_index=True)
    final_gva_df = final_gva_df.drop_duplicates(subset=['LAD_CODE', 'Year'])
    final_gva_df['Year'] = final_gva_df['Year'].astype(int)

    print(f"Successfully loaded {len(final_gva_df)} unique GVA-Year records.")
    return final_gva_df


def load_clean_population_data() -> pd.DataFrame:
    """
    Loads and cleans the population estimates file.
    """

    print("Loading and cleaning Population data...")
    pop_file = RAW_DATA_DIR / "populationestimatesbylocalauthority.xlsx"
    sheet_name = "Population data"

    if not pop_file.exists():
        print("Warning: Population file not found. Skipping.")
        return pd.DataFrame()

    try:
        # Find the header row dynamically
        header_index = find_header_row(pop_file, sheet_name, keywords=['LA code'])
        if header_index is None:
            print("Error: Could not find 'LA code' header in population file. Skipping.")
            return pd.DataFrame()

        # Load with the correct header
        pop_df = pd.read_excel(pop_file, sheet_name=sheet_name, header=header_index)
        pop_df.columns = pop_df.columns.str.strip()

        # Get all year columns
        year_cols = [col for col in pop_df.columns if isinstance(col, int) and col >= 1998]
        if not year_cols:  # Fallback
            year_cols = [col for col in pop_df.columns if str(col).isdigit() and int(col) >= 1998]

        # Check for the correct 'LA code' column
        if 'LA code' not in pop_df.columns or not year_cols:
            print("Error: Population file missing 'LA code' or year columns. Skipping.")
            return pd.DataFrame()

        # Use the correct 'LA code' and 'LA name'
        id_cols = ['LA code', 'LA name']

        pop_long = pop_df[id_cols + year_cols].melt(
            id_vars=id_cols,
            value_vars=year_cols,
            var_name='Year',
            value_name='Population'
        )

        # Rename the correct code column
        pop_long = pop_long.rename(columns={'LA code': 'LAD_CODE'})

        pop_long['Year'] = pop_long['Year'].astype(int)

        print(f"Successfully loaded {len(pop_long)} unique Population-Year records.")
        return pop_long[['LAD_CODE', 'Year', 'Population']]

    except Exception as e:
        print(f"Error processing population file: {e}. Skipping.")
        return pd.DataFrame()


def load_boundaries() -> gpd.GeoDataFrame:
    """
    Loads the LAD GeoJSON boundaries and their pre-calculated centroids.
    """
    print("Loading LAD Boundaries...")
    boundary_file = RAW_DATA_DIR / "Local_Authority_Districts_December_2023_Boundaries_UK_BFE_1230766033994939568.geojson"

    if not boundary_file.exists():
        print(f"Error: Boundary file not found at {boundary_file}")
        sys.exit(1)

    boundaries = gpd.read_file(boundary_file)
    boundaries = boundaries.to_crs(epsg=4326)

    # Select and rename columns
    boundaries = boundaries[['LAD23CD', 'LAD23NM', 'geometry', 'LONG', 'LAT']]
    boundaries = boundaries.rename(columns={
        'LAD23CD': 'LAD_CODE',
        'LAD23NM': 'LAD_NAME',
        'LONG': 'longitude',
        'LAT': 'latitude'
    })

    print("Successfully loaded boundaries and existing centroid coordinates.")
    return boundaries

def load_imd_data() -> pd.DataFrame:
    """
    Load the IMD-2019 LAD summaries and return a tidy
    (LAD_CODE, IMD_Rank) DataFrame.

    Looks first for the column names shown in the 2019 file:
        • 'Local Authority District code (2019)'
        • 'IMD - Rank of average rank'
    Falls back to the shorter legacy aliases if needed.
    """
    print("Loading IMD (Deprivation) data...")
    imd_file = RAW_DATA_DIR / "File_10_-_IoD2019_Local_Authority_District_Summaries_lower-tier.xlsx"

    if not imd_file.exists():
        print(f"Warning: IMD file not found at {imd_file}. Skipping.")
        return pd.DataFrame()

    try:
        # Read the 'IMD' sheet
        imd_df = pd.read_excel(imd_file, sheet_name="IMD", header=0)
        imd_df.columns = imd_df.columns.str.strip()          # tidy up header whitespace

        # Resolve the column names (allowing for aliases)
        code_aliases = [
            "Local Authority District code (2019)",
            "LAD code",
        ]
        rank_aliases = [
            "IMD - Rank of average rank",
            "IMD - Rank of average score",   # older files
        ]

        code_col = next((c for c in code_aliases if c in imd_df.columns), None)
        rank_col = next((c for c in rank_aliases if c in imd_df.columns), None)

        if not code_col or not rank_col:
            print("Error: Expected IMD columns not found. Skipping.")
            return pd.DataFrame()

        # Select, rename, and return
        imd_clean = (
            imd_df[[code_col, rank_col]]
            .rename(columns={code_col: "LAD_CODE", rank_col: "IMD_Rank"})
        )

        print("Successfully loaded IMD data.")
        return imd_clean

    except Exception as e:
        print(f"Error processing IMD file: {e}. Skipping.")
        return pd.DataFrame()


def main():
    """
    Main function to run the full data transformation pipeline.
    """
    # Load all data sources
    boundaries_gdf = load_boundaries()  # Static data
    imd_data = load_imd_data()  # Static data
    gva_data = load_clean_gva_data()  # Time-series data
    pop_data = load_clean_population_data()  # Time-series data

    # Merge all data
    print("Merging all data sources...")

    # Merge the static data (map + IMD)
    static_lad_data = boundaries_gdf.merge(imd_data, on='LAD_CODE', how='left')

    # Merge the time-series data (GVA + Population)
    timeseries_data = gva_data.merge(pop_data, on=['LAD_CODE', 'Year'], how='outer')

    # Final Merge
    print("Joining static map data to time-series data...")

    # Drop the duplicate 'LAD_NAME' from timeseries_data before merging
    master_gdf = static_lad_data.merge(
        timeseries_data.drop(columns=['LAD_NAME']),
        on='LAD_CODE',
        how='left'
    )

    # Save the final processed file
    PROCESSED_DATA_DIR.mkdir(parents=True, exist_ok=True)
    save_path = PROCESSED_DATA_DIR / "master_lad_timeseries_data.gpkg"

    master_gdf.to_file(save_path, driver="GPKG")

    print("\n---------------------------------")
    print(f"✅ SUCCESS! Pipeline complete.")
    print(f"Master file saved to: {save_path}")

    # Clean up 'Year' for printing
    master_gdf = master_gdf.dropna(subset=['Year'])
    master_gdf['Year'] = master_gdf['Year'].astype(int)

    print("\n--- Final Data Head (Oldest Year) ---")
    print(master_gdf[master_gdf['Year'] == master_gdf['Year'].min()].head())
    print("\n--- Final Data Head (Newest Year) ---")
    print(master_gdf[master_gdf['Year'] == master_gdf['Year'].max()].head())

    print("\n--- Final Data Info ---")
    master_gdf.info()
    print("---------------------------------")

    # Save a CSV copy (without geometry)
    print("Saving CSV copy of the data...")
    csv_save_path = PROCESSED_DATA_DIR / "master_lad_timeseries_data.csv"

    # Drop the 'geometry' column
    master_gdf_csv = master_gdf.drop(columns=['geometry'])

    # Save to CSV
    master_gdf_csv.to_csv(csv_save_path, index=False)
    print(f"✅ CSV copy saved to: {csv_save_path}")

    print("\n---------------------------------")
    print(f"✅ SUCCESS! Pipeline complete.")


if __name__ == "__main__":
    main()