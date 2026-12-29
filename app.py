import json
import os
import random
import re
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from itertools import combinations

import pandas as pd
import requests
import streamlit as st
import streamlit.components.v1 as components

st.set_page_config(
    page_title="Quina - Laboratório & Fechamentos",
    page_icon="🍀",
    layout="wide"
)

TOTAL_NUMS = 80
TAMANHO_JOGO = 5
QTD_LINHAS = 8
QTD_COLUNAS = 10
CACHE_FILE = "quina_cache.json"

# Base de contingência caso a Caixa esteja temporariamente fora do ar
FALLBACK_QUINA = [
    [7, 14, 28, 45, 62], [3, 22, 35, 58, 79], [12, 19, 41, 60, 71],
    [5, 27, 33, 52, 68], [1, 18, 39, 44, 76], [9, 25, 48, 63, 75],
    [11, 30, 42, 59, 80], [4, 16, 37, 54, 69], [2, 23, 49, 57, 73],
    [15, 31, 46, 65, 78], [8, 20, 36, 50, 67], [6, 29, 43, 61, 74],
    [10, 26, 38, 55, 70], [13, 24, 40, 53, 77], [17, 32, 47, 64, 72],
    [7, 21, 34, 56, 66], [3, 19, 45, 58, 80], [12, 28, 35, 62, 79],
    [5, 22, 41, 52, 71], [1, 27, 33, 44, 68], [9, 18, 39, 63, 76],
    [11, 25, 48, 59, 75], [4, 30, 42, 54, 73], [2, 16, 37, 57, 69],
    [15, 23, 49, 65, 78], [8, 31, 46, 50, 74], [6, 20, 36, 61, 67],
    [10, 29, 43, 55, 70], [13, 26, 38, 53, 77], [17, 24, 40, 64, 72],
    [7, 32, 47, 56, 66], [3, 21, 34, 58, 80], [12, 19, 45, 60, 79],
    [5, 28, 35, 52, 71], [1, 22, 41, 44, 68], [9, 27, 33, 63, 76],
    [11, 18, 39, 59, 75], [4, 25, 48, 54, 73], [2, 30, 42, 57, 69],
    [15, 16, 37, 65, 78], [8, 23, 49, 50, 74], [6, 31, 46, 61, 67],
    [10, 20, 36, 55, 70], [13, 29, 43, 53, 77], [17, 26, 38, 64, 72],
    [7, 24, 40, 56, 66], [3, 32, 47, 58, 80], [12, 21, 34, 60, 79],
    [5, 19, 45, 52, 71], [1, 28, 35, 44, 68]
]


def salvar_cache_local(concursos, info_txt):
    try:
        payload = {"info": info_txt, "concursos": concursos}
        with open(CACHE_FILE, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False)
    except Exception:
        pass


def carregar_cache_local():
    if not os.path.exists(CACHE_FILE):
        return None, None
    try:
        with open(CACHE_FILE, "r", encoding="utf-8") as f:
            payload = json.load(f)
        concursos = payload.get("concursos", [])
        info = payload.get("info", "Cache Local JSON")
        if isinstance(concursos, list) and len(concursos) >= 5:
            return concursos, info
    except Exception:
        pass
    return None, None


# ==============================================================================
# 1. CONEXÃO AUTOMÁTICA VIA API OFICIAL DA CAIXA
# ==============================================================================
@st.cache_data(ttl=7200, show_spinner=False)
def buscar_50_concursos_caixa():
    """Consulta a API oficial da Caixa e busca os últimos 50 sorteios com multithreading."""
    url_base = "https://servicebus2.caixa.gov.br/portaldeloterias/api/quina"
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
        "Accept": "application/json, text/plain, */*",
    }
    try:
        resp = requests.get(url_base, headers=headers, timeout=10)
        if resp.status_code != 200:
            return None, f"HTTP {resp.status_code}"

        dados_ultimo = resp.json()
        ultimo_num = int(dados_ultimo["numero"])
        data_ultimo = dados_ultimo.get("dataApuracao", "")

        concursos_dict = {
            ultimo_num: sorted([int(d) for d in dados_ultimo["listaDezenas"]])
        }

        alvos = list(range(max(1, ultimo_num - 49), ultimo_num))

        def baixar_concurso(num):
            try:
                r = requests.get(f"{url_base}/{num}", headers=headers, timeout=6)
                if r.status_code == 200:
                    dezenas = [int(d) for d in r.json()["listaDezenas"]]
                    return num, sorted(dezenas)
            except Exception:
                pass
            return num, None

        with ThreadPoolExecutor(max_workers=12) as executor:
            futuros = [executor.submit(baixar_concurso, n) for n in alvos]
            for f in as_completed(futuros):
                n_conc, nums = f.result()
                if nums and len(nums) == 5:
                    concursos_dict[n_conc] = nums

        lista_cronologica = [concursos_dict[k] for k in sorted(concursos_dict.keys())]
        if len(lista_cronologica) >= 5:
            info_txt = f"#{ultimo_num} realizado em {data_ultimo}"
            salvar_cache_local(lista_cronologica, info_txt)
            return lista_cronologica, info_txt
        return None, "Poucos concursos retornados"
    except Exception as exc:
        return None, f"Erro de conexão: {exc}"


# ==============================================================================
# 2. MAPEAMENTO MATEMÁTICO DA MATRIZ 8x10 (QUINA)
# ==============================================================================
@st.cache_data
def get_primos_quina():
    cands = [2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37, 41, 43, 47, 53, 59, 61, 67, 71, 73, 79]
    return [p for p in cands if p <= TOTAL_NUMS]


@st.cache_data
def get_moldura_quina():
    mold = set(range(1, 11)) | set(range(71, 81))
    for r in range(8):
        mold.add(r * 10 + 1)
        mold.add(r * 10 + 10)
    return sorted(list(mold))


@st.cache_data
def get_miolo_quina():
    mold_set = set(get_moldura_quina())
    return [n for n in range(1, 81) if n not in mold_set]


@st.cache_data
def get_quadrantes_quina():
    q1, q2, q3, q4 = [], [], [], []
    for r in range(8):
        for c in range(10):
            num = r * 10 + c + 1
            if r < 4 and c < 5:
                q1.append(num)
            elif r < 4 and c >= 5:
                q2.append(num)
            elif r >= 4 and c < 5:
                q3.append(num)
            else:
                q4.append(num)
    return {
        "Q1 (Noroeste)": sorted(q1),
        "Q2 (Nordeste)": sorted(q2),
        "Q3 (Sudoeste)": sorted(q3),
        "Q4 (Sudeste)": sorted(q4),
    }


@st.cache_data
def get_diagonais_direita_quina():
    return {
        f"Diag Direita {c+1:02d}": sorted([(r * 10) + ((c + r) % 10) + 1 for r in range(8)])
        for c in range(10)
    }


@st.cache_data
def get_diagonais_esquerda_quina():
    return {
        f"Diag Esquerda {c+1:02d}": sorted([(r * 10) + ((c - r) % 10) + 1 for r in range(8)])
        for c in range(10)
    }


def construir_todos_grupos():
    grupos = {
        "Pares": [n for n in range(1, 81) if n % 2 == 0],
        "Ímpares": [n for n in range(1, 81) if n % 2 != 0],
        "Primos": get_primos_quina(),
        "Moldura": get_moldura_quina(),
        "Centro (Miolo)": get_miolo_quina(),
    }
    for l in range(8):
        grupos[f"Linha {l+1}"] = list(range(l * 10 + 1, (l + 1) * 10 + 1))
    for c in range(10):
        grupos[f"Coluna {c+1}"] = [r * 10 + c + 1 for r in range(8)]

    grupos.update(get_diagonais_direita_quina())
    grupos.update(get_diagonais_esquerda_quina())
    return grupos


# ==============================================================================
# 3. MOTOR ESTATÍSTICO, CICLO & FUNIL DE ELLIOTT (TOP 40)
# ==============================================================================
def contar_consecutivos(jogo):
    maior = seq = 1
    for i in range(len(jogo) - 1):
        if jogo[i + 1] == jogo[i] + 1:
            seq += 1
            if seq > maior:
                maior = seq
        else:
            seq = 1
    return maior


def calcular_ciclo_dezenas(historico_completo):
    dezenas_sorteadas = set()
    sorteios_no_ciclo = 0
    numero_ciclo = 1

    for sorteio in historico_completo:
        sorteios_no_ciclo += 1
        dezenas_sorteadas.update(sorteio)
        if len(dezenas_sorteadas) == 80:
            numero_ciclo += 1
            sorteios_no_ciclo = 0
            dezenas_sorteadas = set()

    faltantes = sorted(list(set(range(1, 81)) - dezenas_sorteadas))
    return {
        "numero_ciclo": numero_ciclo,
        "sorteios_no_ciclo": sorteios_no_ciclo,
        "qtd_sorteadas": len(dezenas_sorteadas),
        "qtd_faltantes": len(faltantes),
        "faltantes": faltantes,
    }


def calcular_funil_elliott(historico_fatia):
    total_jogos = len(historico_fatia)
    metade = max(1, total_jogos // 2)
    jogos_antigos = historico_fatia[:metade]
    jogos_recentes = historico_fatia[metade:]

    cnt_antigos = Counter()
    for s in jogos_antigos:
        cnt_antigos.update(s)
    cnt_recentes = Counter()
    for s in jogos_recentes:
        cnt_recentes.update(s)
    cnt_total = Counter()
    for s in historico_fatia:
        cnt_total.update(s)

    scores = {}
    detalhes_funil = []

    for num in range(1, 81):
        f_rec = cnt_recentes[num]
        f_ant = cnt_antigos[num]
        f_tot = cnt_total[num]

        atraso = 0
        for s in reversed(historico_fatia):
            if num in s:
                break
            atraso += 1

        momentum = f_rec - f_ant
        pts_momentum = momentum * 2.5

        pts_fibonacci = 0.0
        if atraso in [1, 2]:
            pts_fibonacci = 4.0
        elif atraso in [3, 4, 5]:
            pts_fibonacci = 3.0
        elif atraso in [6, 7, 8]:
            pts_fibonacci = 1.5
        elif atraso > 15:
            pts_fibonacci = -3.0

        pts_exaustao = -3.5 if (f_rec >= 4 and len(jogos_recentes) <= 10) else 0.0

        score_final = (f_tot * 1.5) + pts_momentum + pts_fibonacci + pts_exaustao
        scores[num] = score_final

        detalhes_funil.append({
            "num": num,
            "score": score_final,
            "f_tot": f_tot,
            "f_rec": f_rec,
            "momentum": momentum,
            "atraso": atraso,
        })

    dezenas_ordenadas = sorted(scores.keys(), key=lambda d: scores[d], reverse=True)
    top_40_elliott = sorted(dezenas_ordenadas[:40])
    return top_40_elliott, sorted(detalhes_funil, key=lambda x: x["score"], reverse=True)


def calcular_estatisticas_dinamicas(historico_fatia, grupos_base):
    cnt_dezenas = Counter()
    for s in historico_fatia:
        cnt_dezenas.update(s)
    ordenados_freq = sorted(range(1, 81), key=lambda d: (cnt_dezenas[d], -d), reverse=True)
    quentes = set(ordenados_freq[:25])
    frias = set(ordenados_freq[55:])

    somas = [sum(s) for s in historico_fatia]
    min_soma = min(somas) if somas else 15
    max_soma = max(somas) if somas else 390
    media_soma = sum(somas) / len(somas) if somas else 202.5

    consecs = [contar_consecutivos(s) for s in historico_fatia]
    max_consec = max(consecs) if consecs else 1

    reps = [
        len(set(historico_fatia[i]) & set(historico_fatia[i - 1]))
        for i in range(1, len(historico_fatia))
    ]
    min_rep = min(reps) if reps else 0
    max_rep = max(reps) if reps else 1

    stats_grupos = {}
    for nome, dezenas in grupos_base.items():
        dez_set = set(dezenas)
        ocorrencias = [len(set(s) & dez_set) for s in historico_fatia]
        stats_grupos[nome] = {
            "min": min(ocorrencias) if ocorrencias else 0,
            "max": max(ocorrencias) if ocorrencias else 5,
            "media": sum(ocorrencias) / len(ocorrencias) if ocorrencias else 0.0,
            "total_saidas": sum(ocorrencias),
            "dezenas": dezenas,
        }

    return {
        "cnt_dezenas": cnt_dezenas,
        "ordenados_freq": ordenados_freq,
        "quentes": quentes,
        "frias": frias,
        "min_soma": min_soma,
        "max_soma": max_soma,
        "media_soma": media_soma,
        "max_consec": max_consec,
        "min_rep": min_rep,
        "max_rep": max_rep,
        "stats_grupos": stats_grupos,
    }


# ==============================================================================
# 4. RENDERIZADORES EM IFRAME (HTML ISOLADO: HEATMAP & VOLANTE)
# ==============================================================================
def renderizar_heatmap_8x10_vibrante(cnt_dezenas, titulo="Mapa de Calor Térmico da Quina (80 Dezenas)"):
    todos_valores = [cnt_dezenas[n] for n in range(1, 81)]
    val_min = min(todos_valores) if todos_valores else 0
    val_max = max(todos_valores) if todos_valores else 1
    delta = max(1, val_max - val_min)

    def obter_estilo_calor(freq):
        ratio = (freq - val_min) / delta
        if freq == 0 or ratio == 0.0:
            return "#dbeafe", "#0369a1"
        if ratio <= 0.25:
            return "#38bdf8", "#075985"
        if ratio <= 0.50:
            return "#22c55e", "#ffffff"
        if ratio <= 0.70:
            return "#eab308", "#713f12"
        if ratio <= 0.88:
            return "#f97316", "#ffffff"
        return "#ef4444", "#ffffff"

    celulas_html = ""
    for r in range(8):
        for c in range(10):
            num = r * 10 + c + 1
            f = cnt_dezenas[num]
            bg, text_color = obter_estilo_calor(f)
            celulas_html += f"""
            <div style="width:50px; height:50px; background:{bg}; color:{text_color}; border-radius:8px; display:flex; flex-direction:column; align-items:center; justify-content:center; font-family:monospace; border:1px solid rgba(0,0,0,0.12); box-shadow:0 1px 3px rgba(0,0,0,0.06);">
                <span style="font-size:16px; font-weight:900; line-height:1.1;">{num:02d}</span>
                <span style="font-size:11px; font-weight:800; opacity:0.95;">{f}x</span>
            </div>
            """

    full_html = f"""
    <!DOCTYPE html>
    <html>
    <head>
      <meta charset="utf-8">
      <style>
        body {{ margin: 0; padding: 0; background: transparent; font-family: sans-serif; display: flex; justify-content: center; }}
        .heat-wrapper {{
            background: #ffffff;
            border: 2px solid #cbd5e1;
            border-radius: 14px;
            padding: 18px;
            width: fit-content;
            box-shadow: 0 4px 16px rgba(0,0,0,0.08);
        }}
        .heat-grid {{
            display: grid;
            grid-template-columns: repeat(10, 50px);
            gap: 6px;
            justify-content: center;
        }}
      </style>
    </head>
    <body>
      <div class="heat-wrapper">
        <div style="font-size:17px; font-weight:800; color:#0369a1; text-align:center; margin-bottom:14px; font-family:sans-serif;">
            {titulo}
        </div>
        <div class="heat-grid">
            {celulas_html}
        </div>
        <div style="display:flex; justify-content:center; flex-wrap:wrap; gap:8px; margin-top:16px; font-size:12px; font-weight:700;">
            <div style="display:flex; align-items:center; gap:4px; background:#f8fafc; padding:4px 9px; border-radius:6px; border:1px solid #e2e8f0;"><span style="width:13px; height:13px; border-radius:3px; background:#dbeafe; border:1px solid #cbd5e1; display:inline-block;"></span> ❄️ Frias ({val_min}x)</div>
            <div style="display:flex; align-items:center; gap:4px; background:#f8fafc; padding:4px 9px; border-radius:6px; border:1px solid #e2e8f0;"><span style="width:13px; height:13px; border-radius:3px; background:#38bdf8; display:inline-block;"></span> 💧 Baixas</div>
            <div style="display:flex; align-items:center; gap:4px; background:#f8fafc; padding:4px 9px; border-radius:6px; border:1px solid #e2e8f0;"><span style="width:13px; height:13px; border-radius:3px; background:#22c55e; display:inline-block;"></span> 🌿 Médias</div>
            <div style="display:flex; align-items:center; gap:4px; background:#f8fafc; padding:4px 9px; border-radius:6px; border:1px solid #e2e8f0;"><span style="width:13px; height:13px; border-radius:3px; background:#eab308; display:inline-block;"></span> ☀️ Aquecidas</div>
            <div style="display:flex; align-items:center; gap:4px; background:#f8fafc; padding:4px 9px; border-radius:6px; border:1px solid #e2e8f0;"><span style="width:13px; height:13px; border-radius:3px; background:#f97316; display:inline-block;"></span> 🔥 Quentes</div>
            <div style="display:flex; align-items:center; gap:4px; background:#f8fafc; padding:4px 9px; border-radius:6px; border:1px solid #e2e8f0;"><span style="width:13px; height:13px; border-radius:3px; background:#ef4444; display:inline-block;"></span> 💥 Top ({val_max}x)</div>
        </div>
      </div>
    </body>
    </html>
    """
    components.html(full_html, height=560, scrolling=False)


def renderizar_card_aposta_colorido(idx, jogo, extra=""):
    dezenas_html = "".join([
        f"<span style='display:inline-flex; align-items:center; justify-content:center; width:34px; height:34px; background:linear-gradient(135deg, #0284c7, #0369a1); color:#ffffff; font-weight:800; font-size:14px; border-radius:50%; margin:0 3px; box-shadow:0 2px 5px rgba(2,132,199,0.35); font-family:monospace;'>{n:02d}</span>"
        for n in jogo
    ])
    soma_val = sum(jogo)
    extra_txt = f"<span style='color:#0369a1; font-weight:700; margin-right:8px;'>{extra}</span>" if extra else ""
    html = f"""
    <div style="background:#ffffff; border:1px solid #bae6fd; border-left:5px solid #0284c7; border-radius:10px; padding:10px 16px; margin:8px 0; display:flex; flex-wrap:wrap; gap:10px; justify-content:space-between; align-items:center; box-shadow:0 2px 8px rgba(0,0,0,0.06);">
        <div style="display:flex; flex-wrap:wrap; align-items:center; gap:12px;">
            <span style="font-weight:800; color:#0f172a; font-size:14px; font-family:sans-serif;">Aposta #{idx:02d}</span>
            <div>{dezenas_html}</div>
        </div>
        <div style="display:flex; align-items:center;">
            {extra_txt}
            <span style="background:#e0f2fe; color:#0369a1; padding:4px 10px; border-radius:12px; font-size:12px; font-weight:700; font-family:sans-serif;">Soma: {soma_val}</span>
        </div>
    </div>
    """
    st.markdown(html, unsafe_allow_html=True)


def renderizar_card_conferencia_colorido(idx, jogo, acertos, tag, qtd):
    dezenas_html = ""
    for n in jogo:
        if n in acertos:
            dezenas_html += f"<span style='display:inline-flex; align-items:center; justify-content:center; width:34px; height:34px; background:linear-gradient(135deg, #16a34a, #15803d); color:#ffffff; font-weight:800; font-size:14px; border-radius:50%; margin:0 3px; box-shadow:0 2px 6px rgba(22,163,74,0.4); font-family:monospace;'>{n:02d}</span>"
        else:
            dezenas_html += f"<span style='display:inline-flex; align-items:center; justify-content:center; width:34px; height:34px; background:#f1f5f9; color:#475569; font-weight:700; font-size:14px; border-radius:50%; margin:0 3px; font-family:monospace; border:1px solid #cbd5e1;'>{n:02d}</span>"

    cor_badge, bg_badge = "#64748b", "#f1f5f9"
    if qtd == 5:
        cor_badge, bg_badge = "#b45309", "#fef3c7"
    elif qtd == 4:
        cor_badge, bg_badge = "#dc2626", "#fee2e2"
    elif qtd == 3:
        cor_badge, bg_badge = "#16a34a", "#dcfce7"
    elif qtd == 2:
        cor_badge, bg_badge = "#0284c7", "#e0f2fe"

    html = f"""
    <div style="background:#ffffff; border:1px solid #e2e8f0; border-left:5px solid {cor_badge}; border-radius:10px; padding:10px 16px; margin:8px 0; display:flex; flex-wrap:wrap; gap:10px; justify-content:space-between; align-items:center; box-shadow:0 2px 6px rgba(0,0,0,0.04);">
        <div style="display:flex; flex-wrap:wrap; align-items:center; gap:12px;">
            <span style="font-weight:700; color:#334155; font-size:14px; font-family:sans-serif;">Bilhete #{idx:02d}</span>
            <div>{dezenas_html}</div>
        </div>
        <span style="background:{bg_badge}; color:{cor_badge}; padding:5px 12px; border-radius:14px; font-size:13px; font-weight:800; font-family:sans-serif;">{tag}</span>
    </div>
    """
    st.markdown(html, unsafe_allow_html=True)


def renderizar_volante_8x10(jogo, titulo=""):
    marcadas = set(jogo)
    celulas_html = ""
    for r in range(8):
        for c in range(10):
            num = r * 10 + c + 1
            if num in marcadas:
                bg = "linear-gradient(135deg, #0284c7, #0369a1)"
                color = "#ffffff"
                border = "2px solid #075985"
                weight = "800"
            else:
                bg = "#f8fafc"
                color = "#475569"
                border = "1px solid #cbd5e1"
                weight = "600"
            celulas_html += f"""
            <div style="width:38px; height:38px; background:{bg}; color:{color}; border:{border}; font-weight:{weight}; border-radius:8px; display:flex; align-items:center; justify-content:center; font-family:monospace; font-size:13px;">
                {num:02d}
            </div>
            """

    full_html = f"""
    <!DOCTYPE html>
    <html>
    <head>
      <meta charset="utf-8">
      <style>
        body {{ margin:0; padding:0; background:transparent; display:flex; justify-content:center; font-family:sans-serif; }}
        .volante-box {{
            background: #ffffff;
            border: 2px solid #0284c7;
            border-radius: 14px;
            padding: 16px;
            width: fit-content;
            box-shadow: 0 4px 16px rgba(2,132,199,0.15);
        }}
        .volante-grid {{
            display: grid;
            grid-template-columns: repeat(10, 38px);
            gap: 6px;
            justify-content: center;
        }}
      </style>
    </head>
    <body>
      <div class="volante-box">
        <div style="font-weight:800; font-size:16px; margin-bottom:12px; color:#0369a1; text-align:center;">
            {titulo}
        </div>
        <div class="volante-grid">
            {celulas_html}
        </div>
      </div>
    </body>
    </html>
    """
    components.html(full_html, height=450, scrolling=False)


# ==============================================================================
# 5. INICIALIZAÇÃO DE ESTADO COM CONCURSOS REAIS DA CAIXA + CACHE LOCAL
# ==============================================================================
if "grupos_base" not in st.session_state:
    st.session_state.grupos_base = construir_todos_grupos()

if "ultimo_erro_api" not in st.session_state:
    st.session_state.ultimo_erro_api = ""

if "historico_sorteios" not in st.session_state:
    with st.spinner("Conectando à API da Caixa e buscando os últimos 50 concursos reais..."):
        dados_oficiais, info_api = buscar_50_concursos_caixa()
        if dados_oficiais and len(dados_oficiais) >= 5:
            st.session_state.historico_sorteios = dados_oficiais
            st.session_state.origem_dados = f"Caixa Oficial ({info_api})"
        else:
            st.session_state.ultimo_erro_api = info_api
            cache_local, info_cache = carregar_cache_local()
            if cache_local:
                st.session_state.historico_sorteios = cache_local
                st.session_state.origem_dados = f"Cache Local ({info_cache})"
            else:
                st.session_state.historico_sorteios = [list(j) for j in FALLBACK_QUINA]
                st.session_state.origem_dados = "Base Local de Contingência"

if "jogos_aleatorios" not in st.session_state:
    st.session_state.jogos_aleatorios = []
if "jogos_fechamento" not in st.session_state:
    st.session_state.jogos_fechamento = []
if "jogos_fechamento_filtrados" not in st.session_state:
    st.session_state.jogos_fechamento_filtrados = []


def sincronizar_filtros_com_historico(stats_atuais, top40):
    st.session_state.filtro_soma_ativo = True
    st.session_state.faixa_soma = (int(stats_atuais["min_soma"]), int(stats_atuais["max_soma"]))
    st.session_state.filtro_consec_ativo = True
    st.session_state.max_consec = int(stats_atuais["max_consec"])
    st.session_state.f_rep_ant_ativo = True
    st.session_state.rep_ant_faixa = (int(stats_atuais["min_rep"]), int(stats_atuais["max_rep"]))
    st.session_state.f_max_coinc_ativo = True
    st.session_state.max_coinc_30 = 2
    st.session_state.f_freq_30_ativo = True
    st.session_state.faixa_quentes = (1, 3)
    st.session_state.faixa_frias = (0, 2)

    st.session_state.filtro_quads_ativo = True
    st.session_state.max_por_quadrante = 2
    st.session_state.min_quadrantes = 3

    for k, v in stats_atuais["stats_grupos"].items():
        eh_padrao = k in ["Pares", "Primos", "Moldura", "Centro (Miolo)"]
        mn, mx = int(v["min"]), int(v["max"])
        st.session_state[f"ativo_{k}"] = eh_padrao
        st.session_state[f"faixa_{k}"] = (mn, mx)

    st.session_state.dezenas_fechamento_input = " ".join([f"{n:02d}" for n in top40])
    st.session_state.jogos_fechamento = []
    st.session_state.jogos_fechamento_filtrados = []


def obter_regras_compiladas():
    regras = []
    for k, dezenas in st.session_state.grupos_base.items():
        if st.session_state.get(f"ativo_{k}", False):
            faixa = st.session_state.get(f"faixa_{k}", (0, 5))
            regras.append((frozenset(dezenas), faixa[0], faixa[1]))
    return regras


# ==============================================================================
# 6. BARRA LATERAL: CONTROLE DINÂMICO
# ==============================================================================
with st.sidebar:
    st.header("Janela Estatística (Quina)")
    total_disponivel = len(st.session_state.historico_sorteios)

    st.info(f"🌐 **Fonte:** {st.session_state.get('origem_dados', 'Caixa Oficial')}")
    if st.session_state.ultimo_erro_api:
        st.caption(f"⚠️ Último aviso API: {st.session_state.ultimo_erro_api}")

    qtd_analise = st.slider(
        "Quantidade de Concursos:",
        min_value=5,
        max_value=total_disponivel,
        value=min(30, total_disponivel),
        step=1,
    )
    st.caption(f"Analisando os últimos {qtd_analise} sorteios.")
    auto_sinc = st.checkbox("Sincronizar Filtros Automaticamente", value=True)

    if st.button("🔄 Atualizar Resultados da Caixa Agora", width="stretch"):
        st.cache_data.clear()
        dados_oficiais, info_api = buscar_50_concursos_caixa()
        if dados_oficiais:
            st.session_state.historico_sorteios = dados_oficiais
            st.session_state.origem_dados = f"Caixa Oficial ({info_api})"
            st.session_state.ultimo_erro_api = ""
            st.success("Resultados oficiais atualizados!")
            st.rerun()
        else:
            st.session_state.ultimo_erro_api = info_api
            st.warning(f"Não foi possível atualizar agora ({info_api}).")

    with st.expander("Inserir Concurso Manual"):
        novo_jogo_txt = st.text_input("5 Dezenas (ex: 07 14 28 45 62):")
        if st.button("Gravar Concurso"):
            nums = [int(n) for n in re.findall(r"\b\d+\b", novo_jogo_txt) if 1 <= int(n) <= 80]
            if len(nums) == 5:
                st.session_state.historico_sorteios.append(sorted(nums))
                salvar_cache_local(st.session_state.historico_sorteios, st.session_state.origem_dados)
                st.success("Concurso da Quina salvo!")
                st.rerun()
            else:
                st.error("Digite exatamente 5 números entre 1 e 80.")

historico_ativo = st.session_state.historico_sorteios[-qtd_analise:]
stats = calcular_estatisticas_dinamicas(historico_ativo, st.session_state.grupos_base)
top40_elliott, lista_funil_detalhada = calcular_funil_elliott(historico_ativo)
ciclo_atual = calcular_ciclo_dezenas(st.session_state.historico_sorteios)
mapa_quadrantes = get_quadrantes_quina()
quads_sets = {k: set(v) for k, v in mapa_quadrantes.items()}

fingerprint_atual = (
    qtd_analise,
    len(st.session_state.historico_sorteios),
    tuple(historico_ativo[-1]) if historico_ativo else (),
)

if "historico_fingerprint" not in st.session_state:
    st.session_state.historico_fingerprint = fingerprint_atual
    sincronizar_filtros_com_historico(stats, top40_elliott)
elif st.session_state.historico_fingerprint != fingerprint_atual:
    st.session_state.historico_fingerprint = fingerprint_atual
    if auto_sinc:
        sincronizar_filtros_com_historico(stats, top40_elliott)


# ==============================================================================
# 7. COMBINATÓRIA, DESDOBRAMENTO (5 DEZENAS) & VALIDAÇÃO
# ==============================================================================
def validar_jogo(
    cand, cand_set, regras_compiladas, f_soma, r_soma, f_consec, m_consec,
    f_rep, r_rep, ult_set, f_coinc, max_c, hist_sets,
    f_freq, r_q, r_f, s_q, s_f,
    f_quads, max_q, min_q, q_sets
):
    if f_soma and not (r_soma[0] <= sum(cand) <= r_soma[1]):
        return False
    if f_consec and contar_consecutivos(cand) > m_consec:
        return False
    for g_set, mn, mx in regras_compiladas:
        qtd = len(cand_set & g_set)
        if qtd < mn or qtd > mx:
            return False
    if f_rep and ult_set:
        rep = len(cand_set & ult_set)
        if not (r_rep[0] <= rep <= r_rep[1]):
            return False
    if f_coinc and hist_sets:
        for pass_set in hist_sets:
            if len(cand_set & pass_set) > max_c:
                return False
    if f_freq:
        if not (r_q[0] <= len(cand_set & s_q) <= r_q[1]):
            return False
        if not (r_f[0] <= len(cand_set & s_f) <= r_f[1]):
            return False
    if f_quads and q_sets:
        contagens = [len(cand_set & s) for s in q_sets.values()]
        if max(contagens) > max_q:
            return False
        if sum(1 for c in contagens if c > 0) < min_q:
            return False
    return True


def gerar_fechamento_guloso_quina(dezenas, garantia, max_candidatos=120_000):
    nums = sorted(dezenas)
    if "Quina" in garantia:
        return [sorted(list(c)) for c in combinations(nums, 5)], 100.0

    k_alvo = 4 if "Quadra" in garantia else (3 if "Terno" in garantia else 2)
    candidatos = list(combinations(nums, 5))
    if not candidatos:
        return [], 0.0

    if len(candidatos) > max_candidatos:
        rng = random.Random(42)
        candidatos = rng.sample(candidatos, max_candidatos)

    alvos_totais = set()
    cand_alvos = {}
    alvo_para_cands = defaultdict(list)

    for idx, c in enumerate(candidatos):
        subs = list(combinations(c, k_alvo))
        cand_alvos[idx] = subs
        for a in subs:
            alvos_totais.add(a)
            alvo_para_cands[a].append(idx)

    total_alvos = len(alvos_totais)
    if total_alvos == 0:
        return [], 100.0

    cobertos = set()
    usados = set()
    escolhidos = []

    while len(cobertos) < total_alvos:
        melhor_idx = -1
        melhor_ganho = 0
        for idx, subs in cand_alvos.items():
            if idx in usados:
                continue
            ganho = sum(1 for a in subs if a not in cobertos)
            if ganho > melhor_ganho:
                melhor_ganho = ganho
                melhor_idx = idx
        if melhor_idx == -1 or melhor_ganho == 0:
            break
        usados.add(melhor_idx)
        escolhidos.append(sorted(list(candidatos[melhor_idx])))
        for a in cand_alvos[melhor_idx]:
            cobertos.add(a)

    taxa = (len(cobertos) / total_alvos) * 100.0
    return escolhidos, taxa


def converter_para_txt(jogos):
    return "\n".join([" ".join([f"{n:02d}" for n in j]) for j in jogos])


def extrair_dezenas_texto(texto):
    numeros = re.findall(r"\b\d+\b", str(texto))
    validos = [int(n) for n in numeros if 1 <= int(n) <= 80]
    return sorted(list(set(validos)))


def ler_arquivo_jogos_txt(conteudo_texto):
    jogos = []
    ignoradas = 0
    for linha in conteudo_texto.splitlines():
        linha_limpa = linha.strip()
        if not linha_limpa or linha_limpa.startswith("#"):
            continue
        nums = [int(n) for n in re.findall(r"\b\d+\b", linha_limpa) if 1 <= int(n) <= 80]
        if len(nums) == 5:
            jogos.append(sorted(nums))
        else:
            ignoradas += 1
    return jogos, ignoradas


# ==============================================================================
# 8. INTERFACE PRINCIPAL
# ==============================================================================
st.title("🍀 Quina: Laboratório & Fechamentos")
st.caption(
    f"Análise Ativa: Últimos {qtd_analise} Concursos ({st.session_state.origem_dados}) • "
    "Matriz 8x10 • Top 40 Elliott • Linhas, Colunas, Moldura & Miolo."
)

tab_fechamento, tab_gerador, tab_conferir, tab_filtros, tab_hist, tab_volante = st.tabs([
    "🎯 Fechamentos & Funil",
    "🚀 Gerador de Apostas",
    "🎟️ Conferir Jogos (TXT)",
    "⚙️ Filtros & Estatísticas",
    f"📜 Concursos ({qtd_analise}), Linhas, Colunas & Heatmap",
    "🗺️ Volante Visual 8x10",
])

hist_sets = [set(j) for j in historico_ativo]
ult_set = set(historico_ativo[-1]) if historico_ativo else set()
linhas_chaves = [f"Linha {i}" for i in range(1, 9)]
colunas_chaves = [f"Coluna {i}" for i in range(1, 11)]
diag_dir = [f"Diag Direita {i:02d}" for i in range(1, 11)]
diag_esq = [f"Diag Esquerda {i:02d}" for i in range(1, 11)]

# ==============================================================================
# ABA: FECHAMENTO & FUNIL DE ELLIOTT (TOP 40 QUINA)
# ==============================================================================
with tab_fechamento:
    st.markdown("### 🔄 Ciclo das Dezenas (Amostra Carregada - 80 Dezenas)")
    col_c1, col_c2, col_c3 = st.columns([1, 1, 3])
    col_c1.metric("Ciclo na Amostra", f"#{ciclo_atual['numero_ciclo']}")
    col_c2.metric("Sorteios no Ciclo", f"{ciclo_atual['sorteios_no_ciclo']}")
    with col_c3:
        st.write(f"**{ciclo_atual['qtd_faltantes']} Dezenas Faltantes para Fechar o Ciclo na Amostra:**")
        if ciclo_atual["faltantes"]:
            st.code(" ".join([f"{n:02d}" for n in ciclo_atual["faltantes"]]))
        else:
            st.success("O ciclo acabou de fechar! Todas as 80 dezenas foram sorteadas.")

    st.divider()
    st.subheader(f"1. Frequência das 80 Dezenas (Últimos {qtd_analise} Concursos)")
    linhas_texto = []
    for r in range(8):
        linha_nums = [f"{r*10+c+1:02d}: {stats['cnt_dezenas'][r*10+c+1]}x" for c in range(10)]
        linhas_texto.append(" | ".join(linha_nums))
    st.text("\n".join(linhas_texto))

    st.divider()
    st.subheader("2. As 40 Dezenas Ranqueadas pelo Funil de Elliott (Top 40)")
    str_sugestao_40 = " ".join([f"{n:02d}" for n in top40_elliott])
    st.code(f"Top 40 Elliott: {str_sugestao_40}")

    with st.expander("Ver Detalhes do Score do Funil (Top 40)"):
        df_funil = pd.DataFrame(lista_funil_detalhada[:40])
        df_funil.columns = ["Dezena", "Score Funil", "Total Saídas", "Saídas Recentes", "Momentum", "Atraso"]
        st.dataframe(df_funil, width="stretch")

    st.divider()
    st.subheader("3. Escolha das Dezenas & Depuração Direta")
    c_fech1, c_fech2 = st.columns([3, 2])
    with c_fech1:
        entrada_manual = st.text_input(
            "Dezenas Selecionadas:",
            key="dezenas_fechamento_input",
            help="Altere os números livremente respeitando o intervalo de 6 a 40 dezenas.",
        )
    with c_fech2:
        gar = st.selectbox(
            "Método de Desdobramento / Garantia (Quina):",
            [
                "Filtros Definidos (Apenas jogos 100% aprovados nas regras)",
                "Quadra (Garante 4 se 5)",
                "Terno (Garante 3 se 5)",
                "Duque (Garante 2 se 5)",
                "Quina (Garante 5 se 5 - 100% Fechado)",
            ],
            key="metodo_desdobramento_sel",
        )

    dezenas_digitadas = extrair_dezenas_texto(entrada_manual)
    st.write(f"Dezenas selecionadas ({len(dezenas_digitadas)}): `{' - '.join([f'{n:02d}' for n in dezenas_digitadas])}`")

    if len(dezenas_digitadas) < 6:
        st.info("Digite pelo menos 6 dezenas para calcular o desdobramento da Quina.")
    elif len(dezenas_digitadas) > 40:
        st.error(f"Você informou {len(dezenas_digitadas)} dezenas. O limite máximo é 40.")
    else:
        if st.button("Calcular e Depurar Jogos 🧮", width="stretch"):
            regras_comp = obter_regras_compiladas()

            if "Filtros Definidos" in gar:
                with st.spinner("Analisando combinações e aplicando filtros ativos diretamente..."):
                    jogos_aprovados = []
                    total_testados = 0
                    teto_limite = 5000

                    for comb in combinations(dezenas_digitadas, 5):
                        total_testados += 1
                        cand = sorted(list(comb))
                        if validar_jogo(
                            cand, set(cand), regras_comp,
                            st.session_state.filtro_soma_ativo, st.session_state.faixa_soma,
                            st.session_state.filtro_consec_ativo, st.session_state.max_consec,
                            st.session_state.f_rep_ant_ativo, st.session_state.rep_ant_faixa, ult_set,
                            st.session_state.f_max_coinc_ativo, st.session_state.max_coinc_30, hist_sets,
                            st.session_state.f_freq_30_ativo, st.session_state.faixa_quentes, st.session_state.faixa_frias,
                            stats["quentes"], stats["frias"],
                            st.session_state.filtro_quads_ativo, st.session_state.max_por_quadrante,
                            st.session_state.min_quadrantes, quads_sets
                        ):
                            jogos_aprovados.append(cand)
                            if len(jogos_aprovados) >= teto_limite:
                                break

                    st.session_state.jogos_fechamento = jogos_aprovados
                    st.session_state.jogos_fechamento_filtrados = jogos_aprovados
                    st.session_state.taxa_cobertura = 100.0
                    st.session_state.total_combinacoes_testadas = total_testados
                    st.session_state.tipo_execucao_sec3 = "filtros_diretos"
            else:
                if len(dezenas_digitadas) > 22 and ("Quadra" in gar or "Terno" in gar):
                    st.warning("⚠️ Universo grande: o cálculo usará amostragem controlada de candidatos para evitar estouro de RAM.")
                with st.spinner("Processando fechamento matemático da Quina..."):
                    j_fech, cob = gerar_fechamento_guloso_quina(dezenas_digitadas, gar)
                    st.session_state.jogos_fechamento = j_fech
                    st.session_state.jogos_fechamento_filtrados = []
                    st.session_state.taxa_cobertura = cob
                    st.session_state.total_combinacoes_testadas = None
                    st.session_state.tipo_execucao_sec3 = "garantia_pura"

    if st.session_state.jogos_fechamento:
        qtd_total = len(st.session_state.jogos_fechamento)
        tipo_exec = st.session_state.get("tipo_execucao_sec3", "garantia_pura")

        st.markdown("#### 📊 Resultado da 3ª Seção (Quina):")
        if tipo_exec == "filtros_diretos":
            testados = st.session_state.get("total_combinacoes_testadas", qtd_total)
            st.success(
                f"🎯 **Depuração Concluída na 3ª Seção:** Das **{testados:,}** combinações testadas, "
                f"**{qtd_total:,} jogos atenderam 100% dos filtros ativos**."
            )
        else:
            st.success(
                f"📦 **Desdobramento Concluído na 3ª Seção:** **{qtd_total:,} apostas geradas** "
                f"com cobertura de **{st.session_state.get('taxa_cobertura', 100):.1f}%**."
            )

        st.download_button(
            "📥 Baixar Jogos da 3ª Seção (.TXT)",
            data=converter_para_txt(st.session_state.jogos_fechamento),
            file_name="quina_jogos_sec3.txt",
            mime="text/plain",
            key="btn_down_sec3",
            width="stretch",
        )

        with st.expander(f"Ver Lista de Apostas da Quina ({qtd_total} jogos)", expanded=True):
            for i, j in enumerate(st.session_state.jogos_fechamento[:100]):
                renderizar_card_aposta_colorido(i + 1, j)
            if qtd_total > 100:
                st.caption(f"Mostrando as primeiras 100 de {qtd_total} apostas geradas. Baixe o TXT para ver todas.")

    st.divider()
    st.subheader("4. Re-depuração Adicional & Upload de Jogos")
    origem_depuracao = st.radio(
        "Selecione a fonte para re-depurar:",
        [
            "Apostas da 3ª Seção (Memória Atual)",
            "📁 Fazer Upload de Arquivo .TXT (Jogos Externos da Quina)",
        ],
        horizontal=True,
    )

    base_para_filtrar = []
    nome_origem = ""

    if "Upload" in origem_depuracao:
        arq_upload = st.file_uploader(
            "Carregue o arquivo .TXT com apostas de 5 dezenas para refinar:",
            type=["txt"],
            key="upload_jogos_pre_depurados",
        )
        if arq_upload is not None:
            conteudo_txt = arq_upload.getvalue().decode("utf-8", errors="ignore")
            base_para_filtrar, ignoradas = ler_arquivo_jogos_txt(conteudo_txt)
            if ignoradas:
                st.caption(f"ℹ️ {ignoradas} linha(s) ignorada(s) por não conterem exatamente 5 dezenas válidas.")
            if base_para_filtrar:
                st.info(f"📂 **{len(base_para_filtrar):,} apostas da Quina** carregadas do arquivo.")
                nome_origem = "Arquivo TXT"
            else:
                st.error("Nenhuma aposta válida de 5 dezenas encontrada no arquivo.")
    else:
        if st.session_state.jogos_fechamento:
            base_para_filtrar = st.session_state.jogos_fechamento
            nome_origem = "Apostas da 3ª Seção"
            st.caption(f"Base disponível para re-filtrar: **{len(base_para_filtrar):,} apostas**.")
        else:
            st.info("Nenhuma aposta gerada na 3ª Seção para re-depurar.")

    if base_para_filtrar:
        if st.button("Executar Nova Passada de Filtros 🧹", width="stretch"):
            regras_comp = obter_regras_compiladas()
            jogos_depurados = []

            with st.spinner("Re-filtrando apostas da Quina..."):
                for c in base_para_filtrar:
                    if validar_jogo(
                        c, set(c), regras_comp,
                        st.session_state.filtro_soma_ativo, st.session_state.faixa_soma,
                        st.session_state.filtro_consec_ativo, st.session_state.max_consec,
                        st.session_state.f_rep_ant_ativo, st.session_state.rep_ant_faixa, ult_set,
                        st.session_state.f_max_coinc_ativo, st.session_state.max_coinc_30, hist_sets,
                        st.session_state.f_freq_30_ativo, st.session_state.faixa_quentes, st.session_state.faixa_frias,
                        stats["quentes"], stats["frias"],
                        st.session_state.filtro_quads_ativo, st.session_state.max_por_quadrante,
                        st.session_state.min_quadrantes, quads_sets
                    ):
                        jogos_depurados.append(c)

            st.session_state.jogos_fechamento_filtrados = jogos_depurados

            qtd_ini = len(base_para_filtrar)
            qtd_fim = len(jogos_depurados)
            if qtd_fim > 0:
                reducao = ((qtd_ini - qtd_fim) / qtd_ini) * 100
                st.success(
                    f"🎉 Re-depuração Concluída ({nome_origem})! De **{qtd_ini:,}** restaram "
                    f"**{qtd_fim:,} bilhetes** (Corte adicional de **{reducao:.1f}%**)."
                )
            else:
                st.error("Nenhum jogo passou pelos filtros atuais.")

        if st.session_state.jogos_fechamento_filtrados:
            st.write(f"### 📋 Jogos Re-depurados ({len(st.session_state.jogos_fechamento_filtrados)} bilhetes):")
            st.download_button(
                "📥 Baixar Lista Re-depurada (.TXT)",
                data=converter_para_txt(st.session_state.jogos_fechamento_filtrados),
                file_name="quina_redepurada_sec4.txt",
                mime="text/plain",
                key="btn_down_sec4",
                width="stretch",
            )
            for i, j in enumerate(st.session_state.jogos_fechamento_filtrados[:100]):
                renderizar_card_aposta_colorido(i + 1, j)

# ==============================================================================
# ABA: GERADOR DE APOSTAS (5 DEZENAS)
# ==============================================================================
with tab_gerador:
    st.subheader("Gerar Combinações Validadas da Quina (5 Dezenas)")
    qtd = st.number_input("Quantidade de Jogos:", min_value=1, max_value=200, value=5)

    if st.button("Gerar Apostas da Quina 🚀", width="stretch"):
        regras_comp = obter_regras_compiladas()
        jogos, unicos, t = [], set(), 0
        pool = list(range(1, 81))

        with st.spinner("Filtrando apostas da Quina segundo as regras..."):
            while len(jogos) < qtd and t < 250_000:
                c = sorted(random.sample(pool, 5))
                ctup = tuple(c)
                if ctup not in unicos:
                    if validar_jogo(
                        c, set(c), regras_comp,
                        st.session_state.filtro_soma_ativo, st.session_state.faixa_soma,
                        st.session_state.filtro_consec_ativo, st.session_state.max_consec,
                        st.session_state.f_rep_ant_ativo, st.session_state.rep_ant_faixa, ult_set,
                        st.session_state.f_max_coinc_ativo, st.session_state.max_coinc_30, hist_sets,
                        st.session_state.f_freq_30_ativo, st.session_state.faixa_quentes, st.session_state.faixa_frias,
                        stats["quentes"], stats["frias"],
                        st.session_state.filtro_quads_ativo, st.session_state.max_por_quadrante,
                        st.session_state.min_quadrantes, quads_sets
                    ):
                        jogos.append(c)
                        unicos.add(ctup)
                t += 1

        st.session_state.jogos_aleatorios = jogos
        if not jogos:
            st.error("Nenhum jogo passou pelos critérios configurados. Alivie alguns filtros na aba de Filtros.")

    if st.session_state.jogos_aleatorios:
        st.success(f"{len(st.session_state.jogos_aleatorios)} jogos gerados:")
        st.download_button(
            "Baixar Jogos da Quina em TXT",
            data=converter_para_txt(st.session_state.jogos_aleatorios),
            file_name="apostas_quina.txt",
            mime="text/plain",
            width="stretch",
        )
        for i, j in enumerate(st.session_state.jogos_aleatorios):
            renderizar_card_aposta_colorido(i + 1, j)

# ==============================================================================
# ABA: CONFERIR JOGOS (ARQUIVO .TXT - QUINA)
# ==============================================================================
with tab_conferir:
    st.subheader("Conferência Oficial da Quina (.TXT)")
    col_res1, col_res2 = st.columns([2, 1])
    with col_res1:
        res_digitado = st.text_input("Digite as 5 dezenas sorteadas:", placeholder="Ex: 07 14 28 45 62")
    with col_res2:
        dezenas_extraidas = extrair_dezenas_texto(res_digitado)
        if len(dezenas_extraidas) == 5:
            st.success(f"Resultado: `{' - '.join([f'{n:02d}' for n in dezenas_extraidas])}`")
        elif res_digitado.strip():
            st.warning(f"{len(dezenas_extraidas)} dezenas digitadas (precisa de 5).")

    st.divider()
    arquivo_enviado = st.file_uploader("Buscar arquivo de apostas (.TXT):", type=["txt"])
    jogos_conferir = []

    if arquivo_enviado is not None:
        try:
            conteudo = arquivo_enviado.getvalue().decode("utf-8")
        except UnicodeDecodeError:
            conteudo = arquivo_enviado.getvalue().decode("latin-1")

        jogos_conferir, ignoradas = ler_arquivo_jogos_txt(conteudo)
        if ignoradas:
            st.caption(f"ℹ️ {ignoradas} linha(s) ignorada(s) por não conterem exatamente 5 dezenas válidas.")
        if jogos_conferir:
            st.write(f"**{len(jogos_conferir)} apostas carregadas do arquivo.**")
        else:
            st.error("Nenhuma aposta válida de 5 dezenas encontrada no arquivo.")
    else:
        st.caption("Ou confira apostas geradas na memória desta sessão:")
        opcao_sessao = st.selectbox(
            "Usar da memória:",
            [
                "Nenhum",
                "Jogos da 3ª Seção (Desdobramento/Filtros Diretos)",
                "Jogos Re-depurados da 4ª Seção",
                "Jogos do Gerador de Apostas",
            ],
        )
        if opcao_sessao == "Jogos da 3ª Seção (Desdobramento/Filtros Diretos)":
            jogos_conferir = st.session_state.jogos_fechamento
        elif opcao_sessao == "Jogos Re-depurados da 4ª Seção":
            jogos_conferir = st.session_state.jogos_fechamento_filtrados
        elif opcao_sessao == "Jogos do Gerador de Apostas":
            jogos_conferir = st.session_state.jogos_aleatorios

    if len(dezenas_extraidas) == 5 and jogos_conferir:
        st.divider()
        so_premiados = st.checkbox("Mostrar apenas apostas premiadas (Duque, Terno, Quadra, Quina)", value=False)
        set_sorteio = set(dezenas_extraidas)
        contadores = {5: 0, 4: 0, 3: 0, 2: 0, 1: 0, 0: 0}
        resultados_processados = []

        for j in jogos_conferir:
            acertos = sorted(list(set(j) & set_sorteio))
            qtd = len(acertos)
            contadores[qtd] += 1
            resultados_processados.append({"jogo": j, "acertos": acertos, "qtd_acertos": qtd})

        resultados_processados.sort(key=lambda x: x["qtd_acertos"], reverse=True)

        m1, m2, m3, m4, m5 = st.columns(5)
        m1.metric("🏆 QUINA (5)", contadores[5])
        m2.metric("🎯 QUADRA (4)", contadores[4])
        m3.metric("🥉 TERNO (3)", contadores[3])
        m4.metric("🥈 DUQUE (2)", contadores[2])
        m5.metric("❌ SEM PRÊMIO", contadores[0] + contadores[1])

        st.divider()
        for idx, item in enumerate(resultados_processados):
            qtd = item["qtd_acertos"]
            if so_premiados and qtd < 2:
                continue

            tag = f"{qtd} acertos"
            if qtd == 5:
                tag = "🏆 QUINA! PARABÉNS!"
            elif qtd == 4:
                tag = "🎯 QUADRA!"
            elif qtd == 3:
                tag = "🥉 TERNO!"
            elif qtd == 2:
                tag = "🥈 DUQUE!"

            renderizar_card_conferencia_colorido(idx + 1, item["jogo"], item["acertos"], tag, qtd)

# ==============================================================================
# ABA: FILTROS & ESTATÍSTICAS
# ==============================================================================
with tab_filtros:
    st.subheader(f"Filtros Calibrados nos Últimos {qtd_analise} Concursos (Quina)")

    c1, c2 = st.columns(2)
    with c1:
        st.checkbox("Filtrar Soma", key="filtro_soma_ativo")
        st.caption(f"Min: {stats['min_soma']} | Max: {stats['max_soma']} | Média: {stats['media_soma']:.1f}")
        if st.session_state.filtro_soma_ativo:
            st.slider("Faixa de Soma:", 15, 390, key="faixa_soma")
    with c2:
        st.checkbox("Limitar Consecutivos", key="filtro_consec_ativo")
        st.caption(f"Maior consecutivo no período: {stats['max_consec']}")
        if st.session_state.filtro_consec_ativo:
            st.slider("Máximo consecutivo:", 1, 5, key="max_consec")

    st.divider()
    ch1, ch2, ch3 = st.columns(3)
    with ch1:
        st.checkbox("Repetição Anterior", key="f_rep_ant_ativo")
        if st.session_state.f_rep_ant_ativo:
            st.slider("Repetidas:", 0, 5, key="rep_ant_faixa")
    with ch2:
        st.checkbox("Teto Coincidência Histórica", key="f_max_coinc_ativo")
        if st.session_state.f_max_coinc_ativo:
            st.slider("Máx acertos na janela analisada:", 1, 5, key="max_coinc_30")
    with ch3:
        st.checkbox("Equilíbrio Quentes/Frias", key="f_freq_30_ativo")
        if st.session_state.f_freq_30_ativo:
            st.slider("Top Quentes:", 0, 5, key="faixa_quentes")
            st.slider("Mais Atrasadas:", 0, 5, key="faixa_frias")

    st.divider()
    st.markdown("### 📐 Filtro de Quadrantes 4x5 (Quina)")
    cq1, cq2, cq3 = st.columns(3)
    with cq1:
        st.checkbox("Ativar Filtro de Quadrantes", key="filtro_quads_ativo")
    with cq2:
        if st.session_state.filtro_quads_ativo:
            st.slider("Máximo por Quadrante:", 1, 4, key="max_por_quadrante")
    with cq3:
        if st.session_state.filtro_quads_ativo:
            st.slider("Mínimo de Quadrantes Presentes:", 1, 4, key="min_quadrantes")

    st.divider()
    st.write("Padrões da Matriz (Quina):")
    for padrao in ["Moldura", "Centro (Miolo)", "Pares", "Ímpares", "Primos"]:
        s_g = stats["stats_grupos"][padrao]
        chk, sl = st.columns([2, 3])
        with chk:
            st.checkbox(f"{padrao} (Saídas: {s_g['total_saidas']})", key=f"ativo_{padrao}")
        with sl:
            if st.session_state.get(f"ativo_{padrao}", False):
                st.slider(f"Faixa {padrao}", 0, 5, key=f"faixa_{padrao}", label_visibility="collapsed")

    st.divider()
    st.write("8 Linhas (Matriz 8x10):")
    cl_btn1, cl_btn2 = st.columns(2)
    with cl_btn1:
        if st.button("Ativar 8 Linhas", width="stretch"):
            for k in linhas_chaves:
                st.session_state[f"ativo_{k}"] = True
            st.rerun()
    with cl_btn2:
        if st.button("Desativar Todas as Linhas", width="stretch"):
            for k in linhas_chaves:
                st.session_state[f"ativo_{k}"] = False
            st.rerun()

    with st.expander("8 Linhas da Matriz"):
        for k in linhas_chaves:
            s_d = stats["stats_grupos"][k]
            chk, sl = st.columns([2, 3])
            with chk:
                st.checkbox(f"{k} (Saídas: {s_d['total_saidas']})", key=f"ativo_{k}")
            with sl:
                if st.session_state.get(f"ativo_{k}", False):
                    st.slider(f"Faixa {k}", 0, 5, key=f"faixa_{k}", label_visibility="collapsed")

    st.divider()
    st.write("10 Colunas (Matriz 8x10):")
    cc_btn1, cc_btn2 = st.columns(2)
    with cc_btn1:
        if st.button("Ativar 10 Colunas", width="stretch"):
            for k in colunas_chaves:
                st.session_state[f"ativo_{k}"] = True
            st.rerun()
    with cc_btn2:
        if st.button("Desativar Todas as Colunas", width="stretch"):
            for k in colunas_chaves:
                st.session_state[f"ativo_{k}"] = False
            st.rerun()

    with st.expander("10 Colunas da Matriz"):
        for k in colunas_chaves:
            s_d = stats["stats_grupos"][k]
            chk, sl = st.columns([2, 3])
            with chk:
                st.checkbox(f"{k} (Saídas: {s_d['total_saidas']})", key=f"ativo_{k}")
            with sl:
                if st.session_state.get(f"ativo_{k}", False):
                    st.slider(f"Faixa {k}", 0, 5, key=f"faixa_{k}", label_visibility="collapsed")

    st.divider()
    st.write("20 Diagonais Cilíndricas (Matriz 8x10):")
    cd_btn1, cd_btn2 = st.columns(2)
    with cd_btn1:
        if st.button("Ativar 20 Diagonais", width="stretch"):
            for i in range(1, 11):
                st.session_state[f"ativo_Diag Direita {i:02d}"] = True
                st.session_state[f"ativo_Diag Esquerda {i:02d}"] = True
            st.rerun()
    with cd_btn2:
        if st.button("Desativar Todas as Diagonais", width="stretch"):
            for i in range(1, 11):
                st.session_state[f"ativo_Diag Direita {i:02d}"] = False
                st.session_state[f"ativo_Diag Esquerda {i:02d}"] = False
            st.rerun()

    with st.expander("10 Diagonais Direitas"):
        for k in diag_dir:
            s_d = stats["stats_grupos"][k]
            chk, sl = st.columns([2, 3])
            with chk:
                st.checkbox(f"{k} (Saídas: {s_d['total_saidas']})", key=f"ativo_{k}")
            with sl:
                if st.session_state.get(f"ativo_{k}", False):
                    st.slider(f"Faixa {k}", 0, 5, key=f"faixa_{k}", label_visibility="collapsed")

    with st.expander("10 Diagonais Esquerdas"):
        for k in diag_esq:
            s_d = stats["stats_grupos"][k]
            chk, sl = st.columns([2, 3])
            with chk:
                st.checkbox(f"{k} (Saídas: {s_d['total_saidas']})", key=f"ativo_{k}")
            with sl:
                if st.session_state.get(f"ativo_{k}", False):
                    st.slider(f"Faixa {k}", 0, 5, key=f"faixa_{k}", label_visibility="collapsed")

# ==============================================================================
# ABA: HISTÓRICO, LINHAS, COLUNAS, MOLDURA/MIOLO & HEATMAP
# ==============================================================================
with tab_hist:
    st.subheader("🔥 Mapa de Calor Térmico da Quina (Heatmap 8x10)")
    st.caption(f"Frequência absoluta das 80 dezenas no recorte dos últimos {qtd_analise} sorteios:")
    renderizar_heatmap_8x10_vibrante(stats["cnt_dezenas"], titulo=f"Heatmap das 80 Dezenas — Últimos {qtd_analise} Concursos")

    st.divider()
    st.subheader(f"Últimos {qtd_analise} Concursos Analisados")
    c_h1, c_h2 = st.columns([3, 2])
    with c_h1:
        dados_tabela = [
            {
                "Concurso": f"#{len(historico_ativo)-idx:02d}",
                "Dezenas": " - ".join([f"{n:02d}" for n in s]),
                "Soma": sum(s),
            }
            for idx, s in enumerate(reversed(historico_ativo))
        ]
        st.dataframe(pd.DataFrame(dados_tabela), width="stretch", height=300)
    with c_h2:
        top_10 = [(d, stats["cnt_dezenas"][d]) for d in stats["ordenados_freq"][:10]]
        st.write("**Top 10 Quentes:** " + ", ".join([f"{d:02d} ({qtd}x)" for d, qtd in top_10]))
        bot_10 = sorted(stats["cnt_dezenas"].items(), key=lambda x: x[1])[:10]
        st.write("**Top 10 Frias:** " + ", ".join([f"{d:02d} ({qtd}x)" for d, qtd in bot_10]))

    st.divider()
    st.subheader("🖼️ Desempenho: Moldura (32 dezenas) vs. Miolo (48 dezenas)")
    col_mold, col_miolo = st.columns(2)
    s_mold = stats["stats_grupos"]["Moldura"]
    s_miolo = stats["stats_grupos"]["Centro (Miolo)"]
    with col_mold:
        st.metric("Moldura (Perímetro Externo)", f"{s_mold['total_saidas']} saídas", f"Média: {s_mold['media']:.2f}")
        st.caption(f"Variação: Mínimo {s_mold['min']} | Máximo {s_mold['max']} dezenas.")
    with col_miolo:
        st.metric("Miolo (Centro Interno)", f"{s_miolo['total_saidas']} saídas", f"Média: {s_miolo['media']:.2f}")
        st.caption(f"Variação: Mínimo {s_miolo['min']} | Máximo {s_miolo['max']} dezenas.")

    st.divider()
    st.subheader("📏 Estatísticas Individuais das 8 Linhas (Quina)")
    dados_linhas = [
        {
            "Linha": k,
            "Total Saídas": stats["stats_grupos"][k]["total_saidas"],
            "Média por Jogo": f"{stats['stats_grupos'][k]['media']:.2f}",
            "Mín": stats["stats_grupos"][k]["min"],
            "Máx": stats["stats_grupos"][k]["max"],
            "Dezenas": " ".join([f"{n:02d}" for n in stats["stats_grupos"][k]["dezenas"]]),
            "Filtro Ativo": "Sim" if st.session_state.get(f"ativo_{k}", False) else "Não",
        }
        for k in linhas_chaves
    ]
    st.dataframe(pd.DataFrame(dados_linhas).sort_values(by="Total Saídas", ascending=False), width="stretch", height=320)

    st.divider()
    st.subheader("📐 Estatísticas Individuais das 10 Colunas (Quina)")
    dados_colunas = [
        {
            "Coluna": k,
            "Total Saídas": stats["stats_grupos"][k]["total_saidas"],
            "Média por Jogo": f"{stats['stats_grupos'][k]['media']:.2f}",
            "Mín": stats["stats_grupos"][k]["min"],
            "Máx": stats["stats_grupos"][k]["max"],
            "Dezenas": " ".join([f"{n:02d}" for n in stats["stats_grupos"][k]["dezenas"]]),
            "Filtro Ativo": "Sim" if st.session_state.get(f"ativo_{k}", False) else "Não",
        }
        for k in colunas_chaves
    ]
    st.dataframe(pd.DataFrame(dados_colunas).sort_values(by="Total Saídas", ascending=False), width="stretch", height=360)

    st.divider()
    st.subheader("Mapeamento dos 4 Quadrantes (4x5 - 20 Dezenas Cada)")
    col_q1, col_q2, col_q3, col_q4 = st.columns(4)
    for idx_q, (nome_q, dezenas_q) in enumerate(mapa_quadrantes.items()):
        total_saidas_quad = sum(stats["cnt_dezenas"][d] for d in dezenas_q)
        alvo_col = [col_q1, col_q2, col_q3, col_q4][idx_q]
        with alvo_col:
            alvo_col.metric(nome_q, f"{total_saidas_quad} saídas")
            alvo_col.caption(" ".join([f"{n:02d}" for n in dezenas_q]))

    st.divider()
    st.subheader("Desempenho das 20 Diagonais (8x10)")
    dados_diags = [
        {
            "Diagonal": k,
            "Total Saídas": stats["stats_grupos"][k]["total_saidas"],
            "Média": f"{stats['stats_grupos'][k]['media']:.2f}",
            "Min": stats["stats_grupos"][k]["min"],
            "Max": stats["stats_grupos"][k]["max"],
            "Dezenas": " ".join([f"{n:02d}" for n in stats["stats_grupos"][k]["dezenas"]]),
            "Ativo": "Sim" if st.session_state.get(f"ativo_{k}", False) else "Não",
        }
        for k in (diag_dir + diag_esq)
    ]
    st.dataframe(pd.DataFrame(dados_diags).sort_values(by="Total Saídas", ascending=False), width="stretch", height=400)

# ==============================================================================
# ABA: VOLANTE VISUAL (8x10 EM AZUL QUINA)
# ==============================================================================
with tab_volante:
    st.subheader("Visualizador da Cartela Oficial da Quina (8x10)")
    opcoes_visualizacao = ["Cartela Vazia"]

    lista_fechamento_ativa = (
        st.session_state.jogos_fechamento_filtrados
        if st.session_state.jogos_fechamento_filtrados
        else st.session_state.jogos_fechamento
    )
    if lista_fechamento_ativa:
        opcoes_visualizacao.extend([f"Aposta Depurada - #{i+1:02d}" for i in range(len(lista_fechamento_ativa[:100]))])
    if st.session_state.jogos_aleatorios:
        opcoes_visualizacao.extend([f"Gerador - #{i+1:02d}" for i in range(len(st.session_state.jogos_aleatorios))])

    escolha = st.selectbox("Selecione um jogo para ver na cartela:", opcoes_visualizacao)
    jogo_exibir = []
    if "Aposta Depurada" in escolha:
        idx = int(escolha.split("#")[1]) - 1
        jogo_exibir = lista_fechamento_ativa[idx]
    elif "Gerador" in escolha:
        idx = int(escolha.split("#")[1]) - 1
        jogo_exibir = st.session_state.jogos_aleatorios[idx]

    renderizar_volante_8x10(jogo_exibir, titulo=escolha)
