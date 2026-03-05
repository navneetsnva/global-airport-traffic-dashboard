import streamlit as st
import plotly.express as px
import plotly.graph_objects as go
import pandas as pd
import geopandas as gpd
import json
import os

# -------------------------------
# Page Configuration
# -------------------------------
st.set_page_config(page_title="Global Airport Dashboard", layout="wide")
st.title("🌍 Global Airport Traffic Dashboard")

# -------------------------------
# Data I/O Helpers (Add/Edit + Persist)
# -------------------------------
DATA_PATH = "data/global_airports.xlsx"

@st.cache_data
def load_airport_data(path: str) -> pd.DataFrame:
    df = pd.read_excel(path)
    df.columns = df.columns.str.strip()
    return df

def save_airport_data(df: pd.DataFrame, path: str):
    folder = os.path.dirname(path)
    if folder:  # avoid os.makedirs("") error when path has no folder
        os.makedirs(folder, exist_ok=True)
    df.to_excel(path, index=False)

# -------------------------------
# Data Management UI (Add/Edit/Save)
# -------------------------------
if "airport_df" not in st.session_state:
    st.session_state.airport_df = load_airport_data(DATA_PATH)

with st.sidebar:
    st.markdown("## 🧩 Data Manager")
    enable_edit = st.toggle("Enable Edit Mode", value=False)

if enable_edit:
    st.subheader("✍️ Edit Airport Records")
    st.caption("Edit any cell, remove rows. Click **Save Changes** to persist to Excel.")

    edited_df = st.data_editor(
        st.session_state.airport_df,
        num_rows="dynamic",
        use_container_width=True,
        key="airport_editor",
    )

    c1, c2, c3 = st.columns(3)

    with c1:
        if st.button("💾 Save Changes"):
            edited_df.columns = edited_df.columns.str.strip()

            required_cols = [
                "Airport", "City", "State", "Country", "Continent",
                "Latitude", "Longitude", "Traffic", "Type"
            ]
            missing = [c for c in required_cols if c not in edited_df.columns]

            if missing:
                st.error(f"Missing required columns: {missing}")
            else:
                save_airport_data(edited_df, DATA_PATH)
                st.session_state.airport_df = edited_df
                st.cache_data.clear()
                st.success("Saved! Dashboard now reflects updated data.")

    with c2:
        if st.button("↩️ Discard Unsaved Changes"):
            st.session_state.airport_df = load_airport_data(DATA_PATH)
            st.success("Reverted to last saved version.")

    with c3:
        uploaded = st.file_uploader("📤 Replace dataset (xlsx)", type=["xlsx"])
        if uploaded is not None:
            new_df = pd.read_excel(uploaded)
            new_df.columns = new_df.columns.str.strip()

            save_airport_data(new_df, DATA_PATH)
            st.session_state.airport_df = new_df
            st.cache_data.clear()
            st.success("Uploaded & replaced dataset!")

st.divider()

# -------------------------------
# Load Data (from session_state so edits reflect)
# -------------------------------
airport_df = st.session_state.airport_df.copy()
airport_df.columns = airport_df.columns.str.strip()

# Drop missing critical values
airport_df = airport_df.dropna(subset=["Latitude", "Longitude", "Traffic"])

# Convert to GeoDataFrame
airport_gdf = gpd.GeoDataFrame(
    airport_df,
    geometry=gpd.points_from_xy(airport_df["Longitude"], airport_df["Latitude"]),
    crs="EPSG:4326",
)

# -------------------------------
# Load World Boundaries (Natural Earth)
# -------------------------------
@st.cache_data
def load_world_boundaries():
    try:
        world = gpd.read_file(gpd.datasets.get_path("naturalearth_lowres"))
        return world
    except Exception:
        return None

world = load_world_boundaries()

# -------------------------------
# Helpers: robust country matching to NaturalEarth "name"
# -------------------------------
def _norm_country(s: str) -> str:
    if s is None:
        return ""
    return str(s).strip().casefold()

def get_world_country_row(world_gdf: gpd.GeoDataFrame, selected_country: str):
    """
    Returns a GeoDataFrame with the matching country polygon (can be empty).
    Tries:
      1) exact match on world['name']
      2) case-insensitive match on world['name']
      3) a small alias map (helps with common dataset variations)
    """
    if world_gdf is None or selected_country == "All":
        return None

    # 1) exact
    wf = world_gdf[world_gdf["name"] == selected_country]
    if not wf.empty:
        return wf

    # 2) case-insensitive
    sc = _norm_country(selected_country)
    wf = world_gdf[world_gdf["name"].astype(str).apply(_norm_country) == sc]
    if not wf.empty:
        return wf

    # 3) aliases (extend if needed)
    aliases = {
        "usa": "United States of America",
        "united states": "United States of America",
        "uk": "United Kingdom",
        "u.k.": "United Kingdom",
        "russia": "Russia",
        "south korea": "South Korea",
        "korea, south": "South Korea",
        "north korea": "North Korea",
        "korea, north": "North Korea",
        "ivory coast": "Côte d'Ivoire",
        "cote d'ivoire": "Côte d'Ivoire",
        "côte d’ivoire": "Côte d'Ivoire",
        # India is usually "India" already, but keep it for safety:
        "republic of india": "India",
        "india": "India",
    }

    mapped = aliases.get(sc, None)
    if mapped:
        wf = world_gdf[world_gdf["name"] == mapped]
        if not wf.empty:
            return wf

        wf = world_gdf[world_gdf["name"].astype(str).apply(_norm_country) == _norm_country(mapped)]
        if not wf.empty:
            return wf

    return world_gdf.iloc[0:0]  # empty gdf

# -------------------------------
# Create color maps for categorical data
# -------------------------------
@st.cache_data
def create_color_map(categories):
    colors = px.colors.qualitative.Plotly + px.colors.qualitative.Set1 + px.colors.qualitative.Set2
    color_map = {}
    for i, cat in enumerate(sorted([c for c in categories if pd.notna(c)])):
        color_map[cat] = colors[i % len(colors)]
    return color_map

unique_continents = airport_df["Continent"].dropna().unique()
unique_countries = airport_df["Country"].dropna().unique()
continent_color_map = create_color_map(unique_continents)
country_color_map = create_color_map(unique_countries)

# -------------------------------
# Filters
# -------------------------------
col1, col2, col3, col4 = st.columns(4)

with col1:
    selected_continent = st.selectbox(
        "Select Continent",
        ["All"] + sorted(airport_df["Continent"].dropna().unique())
    )

# Dynamic Country List based on selected continent
if selected_continent != "All":
    country_options = ["All"] + sorted(
        airport_df[airport_df["Continent"] == selected_continent]["Country"].dropna().unique()
    )
else:
    country_options = ["All"] + sorted(airport_df["Country"].dropna().unique())

with col2:
    selected_country = st.selectbox("Select Country", country_options)

# Dynamic State List based on selected country AND continent
if selected_country != "All":
    state_options = ["All"] + sorted(
        airport_df[airport_df["Country"] == selected_country]["State"].dropna().unique()
    )
elif selected_continent != "All":
    state_options = ["All"] + sorted(
        airport_df[airport_df["Continent"] == selected_continent]["State"].dropna().unique()
    )
else:
    state_options = ["All"] + sorted(airport_df["State"].dropna().unique())

with col3:
    selected_state = st.selectbox("Select State", state_options)

with col4:
    airport_type = st.selectbox(
        "Select Airport Type",
        ["All"] + sorted(airport_df["Type"].dropna().unique())
    )

# -------------------------------
# Filtering Logic using GeoPandas
# -------------------------------
filtered_gdf = airport_gdf.copy()

if selected_continent != "All":
    filtered_gdf = filtered_gdf[filtered_gdf["Continent"] == selected_continent]

if selected_country != "All":
    filtered_gdf = filtered_gdf[filtered_gdf["Country"] == selected_country]

if selected_state != "All":
    filtered_gdf = filtered_gdf[filtered_gdf["State"] == selected_state]

if airport_type != "All":
    filtered_gdf = filtered_gdf[filtered_gdf["Type"] == airport_type]

# -------------------------------
# KPI Calculations
# -------------------------------
total_airports = len(filtered_gdf)
total_traffic = filtered_gdf["Traffic"].sum()

if selected_continent != "All":
    st.info(
        f"📍 Currently viewing: **{selected_continent}**"
        + (f" > **{selected_country}**" if selected_country != "All" else "")
        + (f" > **{selected_state}**" if selected_state != "All" else "")
    )

kpi1, kpi2 = st.columns(2)
with kpi1:
    st.metric("🛫 Total Airports", total_airports)
with kpi2:
    st.metric("👥 Total Passenger Traffic", f"{int(total_traffic):,}")

# -------------------------------
# Display Continent Summary
# -------------------------------
if selected_continent == "All" and not filtered_gdf.empty:
    continent_summary = filtered_gdf.groupby("Continent").agg({
        "Airport": "count",
        "Traffic": "sum"
    }).reset_index()
    continent_summary.columns = ["Continent", "Airport Count", "Total Traffic"]

    with st.expander("🌎 View Continent Summary"):
        st.dataframe(continent_summary, use_container_width=True)

# -------------------------------
# Map Creation using GeoPandas and Plotly
# -------------------------------
if not filtered_gdf.empty:
    fig = go.Figure()

    # --- IMPORTANT FIX: ALWAYS draw boundaries.
    # If a country is selected, draw that country polygon. Otherwise draw world/continent.
    if world is not None:
        if selected_country != "All":
            world_filtered = get_world_country_row(world, selected_country)
        else:
            if selected_continent != "All":
                world_filtered = world[world["continent"] == selected_continent]
            else:
                world_filtered = world

        if world_filtered is not None and not world_filtered.empty:
            world_geojson = json.loads(world_filtered.to_json())
            fig.add_choropleth(
                geojson=world_geojson,
                locations=world_filtered.index,
                z=[1] * len(world_filtered),
                colorscale=[[0, "#f0f0f0"], [1, "#f0f0f0"]],
                showscale=False,
                hoverinfo="none",
                marker_line_color="darkgray",
                marker_line_width=1
            )

    # Determine coloring scheme
    if selected_continent == "All":
        colors = filtered_gdf["Continent"].map(continent_color_map)
        color_title = "Continent"
    else:
        colors = filtered_gdf["Country"].map(country_color_map)
        color_title = "Country"

    # Add airport markers
    fig.add_trace(
        go.Scattergeo(
            lat=filtered_gdf["Latitude"],
            lon=filtered_gdf["Longitude"],
            mode="markers",
            marker=dict(
                size=(filtered_gdf["Traffic"] / filtered_gdf["Traffic"].max()) * 40 + 10,
                color=colors.tolist() if not colors.empty else "blue",
                opacity=0.7,
                line=dict(width=1, color="white"),
            ),
            text=filtered_gdf["Airport"],
            customdata=filtered_gdf[["City", "State", "Country", "Continent", "Traffic", "Type"]],
            hovertemplate=(
                "<b>%{text}</b><br>"
                "City: %{customdata[0]}<br>"
                "State: %{customdata[1]}<br>"
                "Country: %{customdata[2]}<br>"
                "Continent: %{customdata[3]}<br>"
                "Type: %{customdata[5]}<br>"
                "Traffic: %{customdata[4]:,}<br>"
                "<extra></extra>"
            ),
            name="Airports",
            showlegend=False,
        )
    )

    # Add legend items (dummy traces)
    if selected_continent == "All":
        categories = filtered_gdf["Continent"].dropna().unique()
        color_map = continent_color_map
    else:
        categories = filtered_gdf["Country"].dropna().unique()
        color_map = country_color_map

    for category in sorted(categories):
        fig.add_trace(
            go.Scattergeo(
                lat=[None],
                lon=[None],
                mode="markers",
                marker=dict(size=10, color=color_map.get(category, "#333333")),
                name=category,
                showlegend=True,
                legendgroup=color_title,
            )
        )

    # --- IMPORTANT FIX: Better zoom.
    # If a country polygon exists, use its bounds. Otherwise use airport point bounds.
    if selected_country != "All":
        wf = get_world_country_row(world, selected_country) if world is not None else None
        if wf is not None and not wf.empty:
            minx, miny, maxx, maxy = wf.total_bounds  # lon/lat
        else:
            minx, miny, maxx, maxy = filtered_gdf.total_bounds

        fig.update_geos(
            projection_type="natural earth",
            lataxis_range=[miny - 2, maxy + 2],
            lonaxis_range=[minx - 2, maxx + 2],
        )
        title = f"Airports in {selected_country}"

    elif selected_continent != "All":
        minx, miny, maxx, maxy = filtered_gdf.total_bounds
        fig.update_geos(
            projection_type="natural earth",
            lataxis_range=[miny - 5, maxy + 5],
            lonaxis_range=[minx - 5, maxx + 5],
        )
        title = f"{selected_continent} Airports"

    else:
        fig.update_geos(projection_type="natural earth")
        title = "Global Airport Traffic"

    # --- IMPORTANT FIX: Always show country borders
    fig.update_layout(
        title=title,
        margin=dict(l=0, r=0, t=50, b=0),
        height=600,
        legend=dict(
            yanchor="top",
            y=0.99,
            xanchor="left",
            x=0.01,
            bgcolor="rgba(255, 255, 255, 0.8)",
            title=color_title,
        ),
        geo=dict(
            showframe=False,
            showcoastlines=True,
            coastlinecolor="rgb(100, 100, 100)",
            showcountries=True,
            countrycolor="rgb(150, 150, 150)",
            showland=True,
            landcolor="rgb(240, 240, 240)",
            showocean=True,
            oceancolor="rgb(200, 220, 240)",
        ),
    )

    st.plotly_chart(fig, use_container_width=True)

else:
    st.warning("No airports match the selected filters. Try changing filters.")