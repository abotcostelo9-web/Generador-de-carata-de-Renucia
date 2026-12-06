import io
import os
from datetime import date, timedelta
import streamlit as st
from dotenv import load_dotenv
from fpdf import FPDF
from google import genai
from google.genai import types
from PIL import Image, ImageFilter, ImageOps

# Configuración de la página
st.set_page_config(
    page_title="Generador de Carta de Renuncia",
    page_icon="📄",
    layout="centered"
)

# Conexión con Gemini API
load_dotenv()
api_key = os.getenv("GEMINI_API_KEY", "").strip()
client = genai.Client(api_key=api_key)

MESES = [
    "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"
]

def formatear_fecha(fecha_obj):
    return f"{fecha_obj.day} de {MESES[fecha_obj.month - 1]} de {fecha_obj.year}"

def limpiar_firma(archivo_subido):
    """Quita el fondo del papel de la foto, mejora el trazo y recorta bordes vacíos."""
    imagen = Image.open(archivo_subido)
    imagen = ImageOps.exif_transpose(imagen)
    imagen.thumbnail((900, 900))

    rgb = imagen.convert("RGB")
    gris = imagen.convert("L")
    fondo_estimado = gris.filter(ImageFilter.GaussianBlur(radius=30))

    pixeles_limpios = []
    for (r, g, b), val_gris, val_fondo in zip(rgb.getdata(), gris.getdata(), fondo_estimado.getdata()):
        contraste = val_fondo - val_gris
        if contraste > 22:
            factor = 0.65
            pixeles_limpios.append((int(r * factor), int(g * factor), int(b * factor), 255))
        else:
            pixeles_limpios.append((255, 255, 255, 0))

    firma_rgba = Image.new("RGBA", imagen.size)
    firma_rgba.putdata(pixeles_limpios)

    caja_recorte = firma_rgba.getbbox()
    if caja_recorte:
        firma_rgba = firma_rgba.crop(caja_recorte)

    buffer = io.BytesIO()
    firma_rgba.save(buffer, format="PNG")
    return buffer.getvalue(), firma_rgba.size

def limpiar_texto_pdf(texto):
    """Convierte caracteres especiales para evitar errores de codificación en PDF."""
    reemplazos = {
        "“": '"', "”": '"', "‘": "'", "’": "'",
        "—": "-", "–": "-", "•": "-"
    }
    for origen, destino in reemplazos.items():
        texto = texto.replace(origen, destino)
    return texto.encode("latin-1", "replace").decode("latin-1")

def generar_pdf(cuerpo_carta, datos, firma_bytes=None, firma_tamano=None):
    """Genera el PDF A4 en una sola hoja, sin pie de página y con la firma centrada."""
    pdf = FPDF(format="A4")
    pdf.set_margins(left=24, top=22, right=24)
    pdf.set_auto_page_break(auto=False)
    pdf.add_page()

    # --- 1. TÍTULO ÚNICO CENTRADO (SIN LÍNEAS NI NOMBRE ARRIBA) ---
    pdf.set_text_color(25, 25, 25)
    pdf.set_font("Helvetica", style="B", size=15)
    pdf.cell(pdf.epw, 8, "CARTA DE RENUNCIA", align="C", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(8)

    # --- 2. BLOQUE DE FECHA Y DESTINATARIO ---
    pdf.set_font("Helvetica", style="B", size=10.5)
    pdf.set_text_color(30, 30, 30)

    bloque_destinatario = [
        f"{datos['ciudad']}, {datos['fecha_emision']}",
        f"Señor(a): {datos['destinatario']}",
        f"Empresa: {datos['empresa']}",
        f"Área / Referencia: {datos['cargo']}",
        "Presente.-"
    ]
    for linea in bloque_destinatario:
        pdf.set_x(pdf.l_margin)
        pdf.cell(pdf.epw, 5.2, limpiar_texto_pdf(linea), align="L", new_x="LMARGIN", new_y="NEXT")

    pdf.ln(6)

    # --- 3. CUERPO CORTO DE LA CARTA ---
    pdf.set_font("Helvetica", size=10.5)
    pdf.set_text_color(35, 35, 35)

    lineas_cuerpo = [l.rstrip() for l in cuerpo_carta.strip().split("\n")]
    while lineas_cuerpo and lineas_cuerpo[-1].strip().lower().rstrip(",.:") in ["atentamente", ""]:
        lineas_cuerpo.pop()

    texto_seguro = limpiar_texto_pdf("\n".join(lineas_cuerpo))

    for parrafo in texto_seguro.split("\n"):
        pdf.set_x(pdf.l_margin)
        if parrafo.strip() == "":
            pdf.ln(4.0)
        else:
            pdf.multi_cell(pdf.epw, 5.6, parrafo.strip(), align="L")

    # --- 4. DESPEDIDA Y FIRMA CENTRADA (COMO EL PRIMER MODELO) ---
    pdf.ln(7)
    pdf.set_x(pdf.l_margin)
    pdf.set_font("Helvetica", size=10.5)
    pdf.set_text_color(25, 25, 25)
    pdf.cell(pdf.epw, 6, "Atentamente,", align="L", new_x="LMARGIN", new_y="NEXT")

    if firma_bytes and firma_tamano:
        ancho_px, alto_px = firma_tamano
        alto_mm = 18.0
        ancho_mm = alto_mm * (ancho_px / alto_px)
        if ancho_mm > 65.0:
            ancho_mm = 65.0
            alto_mm = ancho_mm * (alto_px / ancho_px)

        pdf.ln(4)
        x_imagen = (210.0 - ancho_mm) / 2.0
        y_imagen = pdf.get_y()
        pdf.image(io.BytesIO(firma_bytes), x=x_imagen, y=y_imagen, w=ancho_mm, h=alto_mm)
        pdf.set_y(y_imagen + alto_mm + 1)
    else:
        pdf.ln(18)

    y_linea = pdf.get_y()
    pdf.set_draw_color(40, 40, 40)
    pdf.set_line_width(0.35)
    pdf.line(65, y_linea, 145, y_linea)
    pdf.ln(2)

    pdf.set_x(pdf.l_margin)
    pdf.set_font("Helvetica", style="B", size=11)
    pdf.cell(pdf.epw, 5.2, limpiar_texto_pdf(datos["nombre"].upper()), align="C", new_x="LMARGIN", new_y="NEXT")

    pdf.set_x(pdf.l_margin)
    pdf.set_font("Helvetica", size=10)
    pdf.cell(pdf.epw, 4.8, limpiar_texto_pdf(datos["cargo"]), align="C", new_x="LMARGIN", new_y="NEXT")

    pdf.set_x(pdf.l_margin)
    pdf.cell(pdf.epw, 4.8, limpiar_texto_pdf(f"DNI: {datos['dni']}"), align="C", new_x="LMARGIN", new_y="NEXT")

    return bytes(pdf.output())

def generar_carta_ia(datos):
    prompt = f"""
    Redacta una carta de renuncia muy breve, directa y formal en español con estos datos:
    - Nombre del trabajador: {datos['nombre']}
    - Puesto de trabajo: {datos['cargo']}
    - Empresa: {datos['empresa']}
    - Último día de trabajo: {datos['ultimo_dia']}
    - Plazo de aviso de 30 días: {datos['exoneracion']}
    - Motivo de salida: {datos['motivo']}
    - Liquidación y certificado: {datos['beneficios']}
    """

    response = client.models.generate_content(
        model="gemini-3.5-flash-lite",
        contents=prompt,
        config=types.GenerateContentConfig(
            system_instruction=(
                "Eres un especialista en redacción laboral en Perú. "
                "Redacta cartas de renuncia cortas, directas al punto y formales para que quepan holgadamente en una sola hoja. "
                "REGLAS ESTRICTAS: "
                "1) NO escribas ciudad, fecha, destinatario ni título al principio. "
                "2) Empieza con 'De mi mayor consideración:' y escribe máximo 3 párrafos cortos (entre 2 y 3 líneas por párrafo, 90 a 120 palabras en total). "
                "3) NO escribas 'Atentamente,', ni rayas de firma, ni el nombre al final. "
                "4) No dejes corchetes ni agregues comentarios."
            ),
            temperature=0.3,
        ),
    )
    return response.text

# --- INTERFAZ EN LENGUAJE CLARO ---
st.title("📄 Crea tu Carta de Renuncia")
st.caption("Llena tus datos en palabras simples y descarga tu carta lista en una sola hoja PDF.")

if not api_key:
    st.error("No se encontró tu clave GEMINI_API_KEY en el archivo .env.")
    st.stop()

st.subheader("1. Tus datos y los de la empresa")
col1, col2 = st.columns(2)

with col1:
    nombre = st.text_input("Tu nombre y apellidos *", placeholder="Ej. Carlos Mendoza Pérez")
    dni = st.text_input("Tu número de DNI *", placeholder="Ej. 74859612")
    cargo = st.text_input(
        "¿En qué puesto trabajas? *",
        placeholder="Ej. Cajero, Vendedor, Asistente, Seguridad...",
        help="Escribe el nombre del puesto o trabajo que realizas en la empresa."
    )
    ciudad = st.text_input("Ciudad donde vives *", value="Lima")

with col2:
    empresa = st.text_input("Nombre de la empresa *", placeholder="Ej. Inversiones del Sur S.A.C.")
    destinatario = st.text_input(
        "¿A quién va dirigida la carta?",
        value="Gerencia de Recursos Humanos",
        help="Si no sabes el nombre de tu jefe directo, déjalo como 'Gerencia de Recursos Humanos'."
    )
    fecha_emision = st.date_input("Fecha en que entregas la carta", value=date.today())
    ultimo_dia = st.date_input("Último día que vas a trabajar", value=date.today() + timedelta(days=7))

st.subheader("2. ¿Cómo será tu salida?")
exoneracion = st.radio(
    "¿Vas a trabajar los 30 días de aviso o quieres salir antes?",
    options=[
        "Quiero salir antes de los 30 días (Pedir permiso para no esperar un mes)",
        "Sí voy a trabajar los 30 días completos de aviso"
    ]
)
st.caption(
    "💡 **¿Qué significa esto?** Por ley, normalmente se avisa con 30 días de anticipación. "
    "Si necesitas retirarte antes, elige la primera opción para pedir permiso formalmente."
)

motivo_opcion = st.selectbox(
    "¿Por qué motivo dejas el trabajo?",
    options=[
        "Por motivos personales y nuevos proyectos",
        "Por una nueva oportunidad de trabajo",
        "Por motivos de estudios",
        "Por motivos familiares",
        "Otro motivo (escribir abajo)"
    ]
)
motivo_personalizado = st.text_input(
    "Si elegiste 'Otro motivo', escríbelo aquí (opcional)",
    placeholder="Ej. Cambio de domicilio a otra ciudad"
)

incluir_beneficios = st.checkbox(
    "Pedir también mi pago final (liquidación) y mi certificado de trabajo",
    value=True,
    help="Sirve para solicitar el pago de tus días trabajados, vacaciones pendientes y tu constancia de trabajo."
)

st.subheader("3. Tu firma (Opcional)")
archivo_firma = st.file_uploader(
    "Sube una foto de tu firma en hoja blanca (JPG o PNG)",
    type=["png", "jpg", "jpeg"],
    help="Firma en una hoja blanca, tómale foto de cerca y súbela aquí. El sistema borrará el fondo automáticamente."
)

firma_bytes = None
firma_tamano = None

if archivo_firma is not None:
    firma_bytes, firma_tamano = limpiar_firma(archivo_firma)
    c_orig, c_limpia = st.columns(2)
    with c_orig:
        st.caption("Foto subida:")
        st.image(archivo_firma, width=180)
    with c_limpia:
        st.caption("Firma recortada y sin fondo:")
        st.image(firma_bytes, width=180)

st.divider()
generar_btn = st.button("✨ Crear mi Carta en PDF", type="primary", use_container_width=True)

if generar_btn:
    if not all([nombre.strip(), dni.strip(), cargo.strip(), empresa.strip(), ciudad.strip()]):
        st.warning("Por favor llena todos los datos marcados con asterisco (*).")
    else:
        motivo_final = motivo_personalizado.strip() if motivo_personalizado.strip() else motivo_opcion
        detalle_plazo = (
            "Solicito la exoneración del plazo de preaviso de 30 días de ley."
            if "antes de los 30 días" in exoneracion
            else "Cumpliré con el plazo de preaviso de 30 días de ley."
        )

        datos_carta = {
            "nombre": nombre.strip(),
            "dni": dni.strip(),
            "cargo": cargo.strip(),
            "ciudad": ciudad.strip(),
            "empresa": empresa.strip(),
            "destinatario": destinatario.strip(),
            "fecha_emision": formatear_fecha(fecha_emision),
            "ultimo_dia": formatear_fecha(ultimo_dia),
            "exoneracion": detalle_plazo,
            "motivo": motivo_final,
            "beneficios": "Incluir brevemente la solicitud de liquidación de beneficios sociales y certificado de trabajo." if incluir_beneficios else "No mencionar"
        }

        with st.spinner("Redactando tu carta breve en una sola hoja..."):
            try:
                texto = generar_carta_ia(datos_carta)
                st.session_state["texto_carta"] = texto
                st.session_state["datos_carta"] = datos_carta
                st.session_state["firma_actual"] = (firma_bytes, firma_tamano)
            except Exception as e:
                st.error(f"Error al generar la carta: {e}")

if "texto_carta" in st.session_state:
    st.subheader("Revisa tu carta antes de descargar")
    texto_editado = st.text_area(
        "Puedes editar cualquier palabra aquí y el PDF se actualiza al instante:",
        value=st.session_state["texto_carta"],
        height=240
    )

    datos_guardados = st.session_state["datos_carta"]
    f_bytes, f_tam = st.session_state["firma_actual"]
    if firma_bytes is not None:
        f_bytes, f_tam = firma_bytes, firma_tamano

    pdf_final = generar_pdf(texto_editado, datos_guardados, f_bytes, f_tam)
    nombre_limpio = datos_guardados["nombre"].replace(" ", "_")

    st.download_button(
        label="📥 Descargar Carta lista en PDF",
        data=pdf_final,
        file_name=f"Carta_Renuncia_{nombre_limpio}.pdf",
        mime="application/pdf",
        type="primary",
        use_container_width=True
    )