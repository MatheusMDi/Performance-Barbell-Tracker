# 🏋️ BarTrack
**Velocity-Based Training — Análise de barra com visão computacional**

Rastreia a trajetória e velocidade da barra em tempo real usando marcadores ArUco.
Sem hardware extra. Só câmera + Python.

---

## Stack
| Camada | Tecnologia |
|--------|-----------|
| Tracking | OpenCV + ArUco (DICT_4X4_50) |
| Métricas | NumPy + SciPy |
| Persistência | JSON local + CSV export |
| Dashboard | Flask + Plotly.js |

---

## Instalação

```bash
cd bartrack
pip install -r requirements.txt
```

---

## Setup físico

### 1. Gerar e imprimir o marcador
```bash
python utils/generate_marker.py --id 0 --size 300
```
- Imprima o arquivo `aruco_4x4_id0.png` **em 5cm × 5cm**
- Cole na barra, paralelo ao chão, visível para a câmera

### 2. Posicionar a câmera
- Lateral ao movimento (90° da barra)
- Câmera fixa — qualquer vibração afeta a calibração
- Distância: 2–4 metros da barra
- Marcador deve estar totalmente visível em toda a amplitude

---

## Uso

### Analisar um vídeo gravado
```bash
python run.py --source data/videos/squat.mp4 --movement "Back Squat" --weight 100
```

### Analisar ao vivo (webcam)
```bash
python run.py --source webcam --movement "Deadlift" --weight 140
```

### Listar sessões salvas
```bash
python run.py --list
```

### Exportar CSV
```bash
python run.py --source videos/squat.mp4 --movement "Back Squat" --weight 100 --export-csv
```

### Abrir dashboard
```bash
python dashboard/app.py
# Acesse: http://localhost:5000
```

---

## Métricas geradas

| Métrica | Descrição |
|---------|-----------|
| `peak_velocity` | Velocidade máxima da rep (m/s) |
| `mean_velocity` | Velocidade média da rep (m/s) |
| `concentric_vel` | Velocidade na fase concêntrica (m/s) |
| `eccentric_vel` | Velocidade na fase excêntrica (m/s) |
| `range_of_motion` | Amplitude vertical (metros) |
| `path_deviation` | Desvio lateral RMS (mm) |
| `duration_s` | Duração da rep (segundos) |

---

## Zonas de velocidade (VBT)

| Velocidade | Zona | Aplicação |
|-----------|------|-----------|
| > 1.0 m/s | Potência máxima | Olímpicos, saltos |
| 0.75–1.0 m/s | Potência | Speed-strength |
| 0.50–0.75 m/s | Força-velocidade | Transição |
| 0.35–0.50 m/s | Força máxima | 1RM approach |
| < 0.35 m/s | Fadiga / falha técnica | Pare a série |

---

## Estrutura do projeto

```
bartrack/
├── run.py                  # CLI principal
├── requirements.txt
├── core/
│   ├── tracker.py          # Motor ArUco + métricas
│   └── storage.py          # JSON + CSV
├── dashboard/
│   └── app.py              # Flask + Plotly dashboard
├── utils/
│   └── generate_marker.py  # Gera ArUco para impressão
└── data/
    ├── videos/             # Vídeos de entrada
    └── sessions/           # Sessões salvas (JSON)
```

---

## Próximos passos (roadmap)

- [ ] Estimativa de 1RM via velocidade (equação de Brzycki adaptada)
- [ ] Alerta sonoro de fadiga (vel < threshold configurável)
- [ ] Comparação de sessões no dashboard
- [ ] Export para planilha Excel com gráficos automáticos
- [ ] Calibração automática com câmera de celular via IP Webcam
- [ ] Integração com MediaPipe para pose estimation (análise corporal)
