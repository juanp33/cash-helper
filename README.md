# GG Poker Analyzer v2

Analizador de hand histories de GGPoker con análisis postflop **conceptual** y persistencia SQLite. Diseñado para escalar exponencialmente con la cantidad de manos cargadas.

## ⚠️ Aviso legal

**Solo para uso post-sesión.** GGPoker prohíbe RTA (asistencia en tiempo real). Esta herramienta es para revisar manos DESPUÉS de jugar y aprender de tus errores. Cerrá GGPoker antes de usarla.

## Instalación

1. Tener Python 3.9+ instalado ([descargar](https://python.org/downloads))
2. Durante la instalación, marcar "Add Python to PATH"
3. Descomprimir el ZIP
4. Doble click en `start.bat`

La primera vez instala Flask automáticamente. Después abre el navegador en `http://127.0.0.1:5000`.

## Workflow

1. Jugás tu sesión en GGPoker
2. Cerrás el cliente
3. Abrís PokerCraft → Hold'em → Seleccionás sesiones → Download
4. Descomprimís el ZIP de PokerCraft
5. Doble click en `start.bat` de este analizador
6. En la web, cargás los archivos `.txt`
7. Revisás dashboard, insights, errores postflop
8. Aprendés y volvés a jugar

Las manos se **acumulan** en SQLite local. No se borran entre sesiones.

## Qué analiza

### Preflop avanzado
Cada decisión preflop la analiza contra rangos GTO completos:
- **RFI** (open raise) por posición
- **vs RFI** (3-bet, call, fold) — distinguiendo VALUE vs BLUFF
- **vs 3-bet** (4-bet de respuesta, call, fold)
- **vs 4-bet** (5-bet jam, call, fold)
- **Squeeze spots** (3-bet con caller en el medio)
- **Cold 4-bet** (4-bet sin haber abierto)
- **vs Limp** (iso-raise o over-limp)

**Cada acción tiene etiqueta:**
- `VALUE` — manos premium que querés jugar por equity
- `BLUFF` — manos con blockers o playability, NO te enamores si te pagan
- `MIXED` — manos límite (jugalas parte del tiempo, ambas son OK)

Esto te enseña a **distinguir tus 3-bets**: cuando 3-beteás con AA es value, cuando lo hacés con A5s es bluff/light, y las líneas postflop son completamente distintas.

### GTO Advisor interactivo
Simulador integrado donde podés probar cualquier situación: seleccionás spot, posición, mano y el sistema te dice qué hacer con explicación conceptual.

### Postflop (conceptual)
No es un solver — aplica **principios pedagógicos** a cada decisión:

1. **Las 4 razones para apostar**: value / semibluff / bluff puro / protección
2. **Pot control**: detecta apuestas con manos medias en turn con scare cards
3. **Range advantage**: evalúa si el board favorece tu rango o el del rival
4. **Texturas de board**: dry/wet/paired/monotone con análisis específico
5. **Sizing apropiado**: chico en dry boards, grande en wet boards
6. **Reacción a scare cards**: overcard al turn, completar flush draws
7. **Ajustes NL2**: marca bluffs sin folding equity como leaks
8. **Coherencia entre calles**: línea preflop → flop → turn → river

### Patrones agregados (escala con manos)
- Performance por posición
- Performance por categoría de board
- Leaks recurrentes (tags conceptuales)
- Tendencias estadísticas

## Cómo escala

| Manos | Qué obtenés |
|-------|-------------|
| 100-500 | Tendencias preliminares, sample chico |
| 1.000-5.000 | VPIP/PFR/3-bet confiables, patrones claros |
| 10.000+ | Análisis significativo por posición y board |
| 50.000+ | Detección estadística de leaks específicos |

## Arquitectura

```
poker_analyzer_v2/
├── core/                    # Modelos y lógica de dominio
│   ├── models.py           # Hand, Action, PlayerSeat, Card
│   ├── boards.py           # Clasificación de texturas, range advantage
│   ├── hand_strength.py    # Evaluación conceptual de fuerza
│   └── ranges.py           # Rangos GTO preflop
├── parsing/                 # Parseo de GG
│   └── gg_parser.py
├── analysis/                # Lógica de análisis
│   ├── preflop.py          # Comparación con GTO
│   ├── postflop.py         # Aplicación de conceptos
│   ├── patterns.py         # Agregados y leaks globales
│   └── pipeline.py         # Orquesta todo
├── db/                      # Persistencia
│   └── sqlite_store.py     # SQLite local
├── web/                     # Flask UI
│   ├── app.py
│   └── templates/
├── data/                    # DB (se crea sola)
├── uploads/                 # Archivos cargados (se crea sola)
├── requirements.txt
├── start.bat                # Launcher Windows
└── README.md
```

## Resetear

En la página de upload hay botón "Reset completo" que borra la DB y archivos.

O manualmente: borrar la carpeta `data/`.

## Limitaciones conscientes

- El análisis postflop es **conceptual, no exacto**. No es un solver.
- Multiway pots tienen análisis básico.
- Side pots y all-ins complejos son aproximados.
- El evaluador de fuerza categoriza por tier, no calcula equity exacta.

Estas decisiones son **deliberadas**: priorizan pedagogía sobre exactitud. El objetivo es que aprendas a pensar como un pro, no a memorizar soluciones de solver.

## Privacidad

- Todo es local. Nada se envía a internet.
- La DB SQLite vive en `data/hands.db` en tu PC.
- Archivos cargados van a `uploads/`.
