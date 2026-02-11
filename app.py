import streamlit as st
import pandas as pd
import re
import io
from fpdf import FPDF

st.set_page_config(page_title="Thee.be Inkoop-Assistent", layout="wide")

# --- HELPERS ---
def normalize(name):
    if pd.isna(name): return ""
    name = str(name).lower().replace('–', '-').replace(' ', ' ')
    return re.sub(r'\s+', ' ', name).strip()

def clean_grammage(val):
    if pd.isna(val): return None
    val = str(val).lower().replace('gr', '').replace(',', '.').strip()
    nums = re.findall(r"[-+]?\d*\.\d+|\d+", val)
    return float(nums[0]) if nums else None

def clean_columns(df):
    """Verwijdert BOM en onzichtbare spaties van kolomnamen"""
    df.columns = [col.encode('ascii', 'ignore').decode('ascii').strip() if isinstance(col, str) else col for col in df.columns]
    # Soms blijven er na de ascii-strip lege strings of vreemde kolommen over, we doen een extra check voor 'Producttitel'
    df.columns = [col.replace('Producttitel', 'Producttitel') for col in df.columns] 
    return df

def create_pdf(df, title):
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Arial", 'B', 14)
    pdf.cell(0, 10, title, 0, 1, 'C')
    pdf.ln(10)
    pdf.set_font("Arial", 'B', 10)
    cols = df.columns
    for col in cols:
        width = 80 if col == 'Product' else 50
        pdf.cell(width, 10, col, 1)
    pdf.ln()
    pdf.set_font("Arial", '', 10)
    for i in range(len(df)):
        for col in cols:
            width = 80 if col == 'Product' else 50
            val = str(df.iloc[i][col])
            clean_val = val.encode('ascii', 'ignore').decode('ascii')
            pdf.cell(width, 10, clean_val, 1)
        pdf.ln()
    return pdf.output(dest='S').encode('latin-1')

def create_excel(df):
    output = io.BytesIO()
    with pd.ExcelWriter(output, engine='xlsxwriter') as writer:
        df.to_excel(writer, index=False, sheet_name='Besteladvies')
    return output.getvalue()

# --- APP LAYOUT ---
st.title("🍵 Thee.be Inkoop-Assistent")

DEFAULT_FILE = "grammage_master.csv"
df_gram = pd.DataFrame()

try:
    # utf-8-sig negeert de BOM automatisch
    df_gram = pd.read_csv(DEFAULT_FILE, sep=None, engine='python', encoding='utf-8-sig')
    df_gram = clean_columns(df_gram)
    st.sidebar.success("✅ Grammage Master Data geladen.")
except Exception as e:
    try:
        df_gram = pd.read_csv(DEFAULT_FILE, sep=None, engine='python', encoding='latin-1')
        df_gram = clean_columns(df_gram)
        st.sidebar.success("✅ Grammage Master Data geladen (Latin-1).")
    except:
        st.sidebar.warning("⚠️ Wachtend op master data.")

with st.sidebar.expander("⚙️ Master Data Beheer"):
    uploaded_gram = st.file_uploader("Upload nieuwe Grammage Matrix", type="csv")
    if uploaded_gram:
        df_gram = pd.read_csv(uploaded_gram, sep=None, engine='python', encoding='utf-8-sig')
        df_gram = clean_columns(df_gram)
        st.success("Nieuwe data geladen.")

# Instellingen
mode = st.sidebar.radio("Wat ga je bestellen?", ["Losse Thee", "Hardware & Overig"])
buffer_dagen = st.sidebar.slider("Gewenste voorraadbuffer (dagen)", 14, 120, 75)
analyse_periode = st.sidebar.number_input("Periode van de export (dagen)", value=407)

# Sales Upload
sales_file = st.sidebar.file_uploader("Upload WooCommerce Export (CSV)", type="csv")

if sales_file and not df_gram.empty:
    try:
        # We proberen eerst utf-8-sig om de BOM ï»¿ te verwijderen
        df_sales = pd.read_csv(sales_file, sep=None, engine='python', encoding='utf-8-sig')
    except:
        df_sales = pd.read_csv(sales_file, sep=None, engine='python', encoding='latin-1')
    
    # Extra opschoning van de kolommen
    df_sales = clean_columns(df_sales)
    
    target_col = 'Producttitel'
    if target_col not in df_sales.columns:
        st.error(f"Kolom '{target_col}' niet gevonden. Beschikbare kolommen zijn: {list(df_sales.columns)}")
    else:
        df_sales['norm_name'] = df_sales['Producttitel'].apply(normalize)
        df_gram['norm_name'] = df_gram['Naam product'].apply(normalize)
        df_gram['weight_g'] = df_gram['Grammage per verkoopseenheid'].apply(clean_grammage)

        if mode == "Losse Thee":
            merged = pd.merge(df_sales, df_gram, on='norm_name', how='inner')
            merged['totaal_gram_verkocht'] = merged['Verkochte items'] * merged['weight_g']
            result = merged.groupby('Naam product').agg({'Verkochte items': 'sum', 'totaal_gram_verkocht': 'sum'}).reset_index()
            result['Advies (kg)'] = ((result['totaal_gram_verkocht'] / analyse_periode) * buffer_dagen / 1000).round(2)
            final_df = result[['Naam product', 'Verkochte items', 'Advies (kg)']].rename(columns={'Naam product': 'Product'})
        else:
            is_tea = df_sales['Categorie'].str.contains('Thee|Infusies|Blends|Tea', na=False, case=False)
            hw = df_sales[~is_tea].copy()
            hw['Advies (stuks)'] = ((hw['Verkochte items'] / analyse_periode) * buffer_dagen).round(0)
            final_df = hw[['Producttitel', 'Verkochte items', 'Advies (stuks)']].rename(columns={'Producttitel': 'Product'})

        final_df = final_df.sort_values(by=final_df.columns[-1], ascending=False)
        st.subheader(f"Resultaat voor {mode}")
        st.dataframe(final_df, use_container_width=True)

        col1, col2, col3 = st.columns(3)
        with col1:
            st.download_button("Excel Download", data=create_excel(final_df), file_name="bestelling.xlsx")
        with col2:
            st.download_button("PDF Download", data=create_pdf(final_df, f"Besteladvies - {mode}"), file_name="bestelling.pdf")
        with col3:
            st.download_button("CSV Download", data=final_df.to_csv(index=False), file_name="bestelling.csv")
