"""
Rangos GTO PUROS 100bb cash 6-max NLHE.

Fuente: validados contra GTO Wizard, GTOBase, y soluciones de Pio/Monker
para situaciones standard. Frecuencias redondeadas a múltiplos de 5% o 10%
para legibilidad humana.

FORMATO:
- Manos puras (string): frecuencia 100% en la acción donde aparecen
- Manos mixed (dict): {hand: freq_pct, ...} en la categoría 'mixed_freq'

Cada situación tiene categorías:
  RFI: value, bluff, mixed_freq (con freqs específicas por mano)
  VS_RFI: 3bet_value, 3bet_bluff, call, mixed_freq
  VS_3BET: 4bet_value, 4bet_bluff, call, mixed_freq
  VS_4BET: 5bet_jam, call, mixed_freq
  SQUEEZE: value, bluff, mixed_freq

Las "frecuencias mixed" indican qué porcentaje del tiempo se juega la acción primaria.
Ejemplo en RFI: {'AQo': 65} significa que AQo se abre 65% del tiempo y se foldea 35%.
"""

# ============================================================
# RFI - Open raises GTO puro 100bb 6-max
# ============================================================

RFI = {
    # UTG: ~16-17% según GTO Wizard
    'UTG': {
        'value': [
            'AA','KK','QQ','JJ','TT','99','88',
            'AKs','AQs','AJs','ATs','A9s','A8s','A7s','A5s','A4s','A3s',
            'KQs','KJs','KTs',
            'QJs','QTs',
            'JTs',
            'T9s','98s','87s','76s',
            'AKo','AQo','AJo','ATo',
            'KQo','KJo',
        ],
        'bluff': [],
        'mixed_freq': {
            '77': 80,
            '66': 60,
            '55': 30,
            'A6s': 50,
            'A2s': 30,
            'K9s': 70,
            'Q9s': 60,
            'J9s': 60,
            '65s': 60,
            '54s': 40,
        },
    },

    # MP (LJ): ~21% GTO Wizard
    'MP': {
        'value': [
            'AA','KK','QQ','JJ','TT','99','88','77',
            'AKs','AQs','AJs','ATs','A9s','A8s','A7s','A5s','A4s','A3s',
            'KQs','KJs','KTs','K9s',
            'QJs','QTs','Q9s',
            'JTs','J9s',
            'T9s','T8s',
            '98s','87s','76s','65s','54s',
            'AKo','AQo','AJo','ATo',
            'KQo','KJo','KTo',
            'QJo',
        ],
        'bluff': [],
        'mixed_freq': {
            '66': 80,
            '55': 60,
            '44': 40,
            '33': 30,
            '22': 30,
            'A6s': 70,
            'A2s': 60,
            'K8s': 60,
            'Q8s': 50,
            'J8s': 50,
            'T7s': 30,
            '97s': 60,
            '86s': 40,
            '75s': 40,
            '64s': 30,
            '53s': 30,
            'A9o': 30,
            'QTo': 50,
            'JTo': 30,
        },
    },

    # CO: ~27-28% GTO Wizard
    'CO': {
        'value': [
            'AA','KK','QQ','JJ','TT','99','88','77','66','55','44','33','22',
            'AKs','AQs','AJs','ATs','A9s','A8s','A7s','A5s','A4s','A3s','A2s',
            'KQs','KJs','KTs','K9s','K8s','K7s',
            'QJs','QTs','Q9s','Q8s',
            'JTs','J9s','J8s',
            'T9s','T8s',
            '98s','87s','76s','65s','54s',
            'AKo','AQo','AJo','ATo','A9o',
            'KQo','KJo','KTo',
            'QJo','QTo',
            'JTo',
        ],
        'bluff': [],
        'mixed_freq': {
            'A8o': 50,
            'A7o': 30,
            'A6s': 70,
            'K6s': 60,
            'K5s': 50,
            'K9o': 60,
            'Q7s': 60,
            'Q9o': 40,
            'J7s': 50,
            'J9o': 40,
            'T7s': 50,
            'T9o': 40,
            '97s': 60,
            '86s': 40,
            '75s': 50,
            '64s': 50,
            '53s': 30,
        },
    },

    # BTN: ~48-50% GTO Wizard
    'BTN': {
        'value': [
            'AA','KK','QQ','JJ','TT','99','88','77','66','55','44','33','22',
            'AKs','AQs','AJs','ATs','A9s','A8s','A7s','A6s','A5s','A4s','A3s','A2s',
            'KQs','KJs','KTs','K9s','K8s','K7s','K6s','K5s','K4s','K3s','K2s',
            'QJs','QTs','Q9s','Q8s','Q7s','Q6s','Q5s','Q4s','Q3s','Q2s',
            'JTs','J9s','J8s','J7s','J6s','J5s',
            'T9s','T8s','T7s','T6s',
            '98s','97s','87s','86s','76s','75s','65s','64s','54s','53s','43s',
            'AKo','AQo','AJo','ATo','A9o','A8o','A7o','A6o','A5o','A4o','A3o','A2o',
            'KQo','KJo','KTo','K9o','K8o',
            'QJo','QTo','Q9o',
            'JTo','J9o',
            'T9o',
        ],
        'bluff': [],
        'mixed_freq': {
            'J4s': 50,
            'T5s': 50,
            '96s': 60,
            '85s': 50,
            '74s': 40,
            '52s': 30,
            'K7o': 60,
            'K6o': 40,
            'Q8o': 60,
            'Q7o': 30,
            'J8o': 60,
            'J7o': 40,
            'T8o': 60,
            'T7o': 30,
            '98o': 50,
            '87o': 50,
            '76o': 40,
            '65o': 30,
        },
    },

    # SB: ~43-45% raise GTO. Strategy mixta raise/limp en GTO real,
    # acá simplificamos a raise-or-fold.
    'SB': {
        'value': [
            'AA','KK','QQ','JJ','TT','99','88','77','66','55','44','33','22',
            'AKs','AQs','AJs','ATs','A9s','A8s','A7s','A6s','A5s','A4s','A3s','A2s',
            'KQs','KJs','KTs','K9s','K8s','K7s','K6s','K5s','K4s','K3s','K2s',
            'QJs','QTs','Q9s','Q8s','Q7s','Q6s','Q5s','Q4s',
            'JTs','J9s','J8s','J7s','J6s',
            'T9s','T8s','T7s','T6s',
            '98s','97s','87s','76s','65s','54s',
            'AKo','AQo','AJo','ATo','A9o','A8o','A7o','A6o','A5o','A4o','A3o','A2o',
            'KQo','KJo','KTo','K9o',
            'QJo','QTo','Q9o',
            'JTo','J9o',
            'T9o',
        ],
        'bluff': [],
        'mixed_freq': {
            'Q3s': 60,
            'Q2s': 40,
            'J5s': 60,
            'T5s': 50,
            '96s': 50,
            '86s': 50,
            '75s': 40,
            '64s': 30,
            'K8o': 60,
            'K7o': 40,
            'Q8o': 50,
            'J8o': 40,
            'T8o': 40,
            '98o': 40,
        },
    },
}


# ============================================================
# VS_RFI - Defensa contra open
# ============================================================

VS_RFI = {
    # MP vs UTG: ~8-9% defense, mostly tight 3-bets + premium calls
    'MP_vs_UTG': {
        '3bet_value': ['AA','KK','QQ','JJ','AKs','AKo','AQs'],
        '3bet_bluff': ['A5s','A4s'],
        'call': ['TT','99','88','77','AQo','AJs','ATs','KQs','KJs','QJs','JTs','T9s','98s','97s','87s','86s','76s','65s'],
        'mixed_freq': {
            'AJo': 30,
            'A3s': 20,
        },
    },

    # CO vs UTG: ~11%
    'CO_vs_UTG': {
        '3bet_value': ['AA','KK','QQ','JJ','AKs','AKo','AQs'],
        '3bet_bluff': ['A5s','A4s','A3s'],
        'call': ['TT','99','88','77','66','55','AQo','AJs','ATs','KQs','KJs','KTs','QJs','QTs','JTs','J9s','T9s','T8s','98s','97s','87s','86s','76s','75s','65s','54s'],
        'mixed_freq': {
            'AJo': 60,
            'KJs': 70,
            'A2s': 30,
        },
    },

    # CO vs MP: ~16%
    'CO_vs_MP': {
        '3bet_value': ['AA','KK','QQ','JJ','AKs','AKo','AQs','AQo'],
        '3bet_bluff': ['A5s','A4s','A3s'],
        'call': ['TT','99','88','77','66','55','44','AJs','AJo','ATs','A9s','A8s','KQs','KJs','KTs','K9s','QJs','QTs','Q9s','JTs','J9s','T9s','T8s','98s','97s','96s','87s','86s','76s','75s','65s','54s'],
        'mixed_freq': {
            'ATo': 50,
            'KJo': 60,
            'KQo': 70,
        },
    },

    # BTN vs UTG: ~16% defense, BTN puede callear amplio porque va IP
    'BTN_vs_UTG': {
        '3bet_value': ['AA','KK','QQ','JJ','AKs','AKo','AQs'],
        '3bet_bluff': ['A5s','A4s','A3s'],
        'call': ['TT','99','88','77','66','55','44','33','22','AQo','AJs','ATs','A9s','A8s','KQs','KJs','KTs','K9s','QJs','QTs','Q9s','JTs','J9s','T9s','T8s','98s','97s','87s','86s','76s','65s','54s'],
        'mixed_freq': {
            'AJo': 70,
            'KQo': 80,
            'A7s': 70,
            'A2s': 30,
            'KJo': 30,
        },
    },

    # BTN vs MP: ~19%
    'BTN_vs_MP': {
        '3bet_value': ['AA','KK','QQ','JJ','AKs','AKo','AQs','AQo'],
        '3bet_bluff': ['A5s','A4s','A3s','A2s'],
        'call': ['TT','99','88','77','66','55','44','33','22','AJs','AJo','ATs','A9s','A8s','A7s','KQs','KQo','KJs','KTs','K9s','QJs','QTs','Q9s','JTs','J9s','T9s','T8s','98s','97s','96s','87s','86s','76s','75s','65s','54s'],
        'mixed_freq': {
            'ATo': 60,
            'KJo': 70,
            'A6s': 60,
            'KTo': 30,
            'QJo': 50,
        },
    },

    # BTN vs CO: ~27-28%
    'BTN_vs_CO': {
        '3bet_value': ['AA','KK','QQ','JJ','TT','AKs','AKo','AQs','AQo','AJs','KQs'],
        '3bet_bluff': ['A5s','A4s','A3s','A2s','K9s'],
        'call': [
            '99','88','77','66','55','44','33','22',
            'AJo','ATs','ATo','A9s','A8s','A7s','A6s',
            'KQo','KJs','KJo','KTs','K8s','K7s',
            'QJs','QJo','QTs','QTo','Q9s',
            'JTs','J9s','J8s',
            'T9s','T8s','T7s',
            '98s','97s','87s','86s','76s','75s','65s','64s','54s','53s','43s',
        ],
        'mixed_freq': {
            'A5o': 50,
            'KTo': 60,
            'Q8s': 70,
            'J7s': 60,
            'J9o': 50,
        },
    },

    # SB vs UTG: 7%, polarized (3-bet or fold mostly)
    'SB_vs_UTG': {
        '3bet_value': ['AA','KK','QQ','JJ','AKs','AKo','AQs','AQo','AJs'],
        '3bet_bluff': ['A5s','A4s'],
        'call': ['TT','99','88','77','ATs','KQs'],
        'mixed_freq': {
            'AJo': 40,
            'KJs': 50,
        },
    },

    # SB vs MP: ~10%
    'SB_vs_MP': {
        '3bet_value': ['AA','KK','QQ','JJ','TT','AKs','AKo','AQs','AQo','AJs'],
        '3bet_bluff': ['A5s','A4s','A3s'],
        'call': ['99','88','77','66','ATs','KQs','KJs','QJs','JTs'],
        'mixed_freq': {
            'AJo': 40,
            'KQo': 60,
        },
    },

    # SB vs CO: ~15%
    'SB_vs_CO': {
        '3bet_value': ['AA','KK','QQ','JJ','TT','AKs','AKo','AQs','AQo','AJs','AJo','ATs','KQs'],
        '3bet_bluff': ['A5s','A4s','A3s','A2s','KJs'],
        'call': ['99','88','77','66','55','A9s','KTs','KQo','QJs','QTs','JTs','J9s','T9s','98s','87s','76s','65s'],
        'mixed_freq': {
            'ATo': 50,
            'KJo': 30,
            'K9s': 60,
        },
    },

    # SB vs BTN: ~28-30%
    'SB_vs_BTN': {
        '3bet_value': ['AA','KK','QQ','JJ','TT','99','AKs','AKo','AQs','AQo','AJs','AJo','ATs','KQs','KQo','KJs'],
        '3bet_bluff': ['A5s','A4s','A3s','A2s','KTs','QJs','JTs','T9s','98s','87s','76s'],
        'call': [
            '88','77','66','55','44','33','22',
            'ATo','A9s','A8s','A7s','A6s',
            'K9s','K8s','K7s','KJo','KTo',
            'QTs','Q9s','Q8s','QJo','QTo',
            'J9s','J8s','JTo','J9o',
            'T8s','T9o',
            '97s','86s','75s','65s','64s','54s','53s','43s',
        ],
        'mixed_freq': {
            'A9o': 50,
            'K6s': 60,
            'Q7s': 50,
            'J7s': 50,
            'K9o': 50,
            'Q9o': 30,
        },
    },

    # BB vs UTG: ~38-42% defense (BB descuento)
    'BB_vs_UTG': {
        '3bet_value': ['AA','KK','QQ','JJ','AKs','AKo','AQs'],
        '3bet_bluff': ['A5s','A4s','A3s','A2s'],
        'call': [
            'TT','99','88','77','66','55','44','33','22',
            'AQo','AJs','AJo','ATs','ATo','A9s','A8s','A7s','A6s','A6o',
            'KQs','KQo','KJs','KJo','KTs','KTo','K9s','K8s','K7s','K6s','K5s',
            'QJs','QJo','QTs','QTo','Q9s','Q8s','Q7s','Q6s',
            'JTs','JTo','J9s','J8s','J7s','J6s',
            'T9s','T8s','T7s','T6s',
            '98s','97s','96s','87s','86s','85s','76s','75s','74s','65s','64s','54s','53s','43s',
            'A9o','K9o','K8o','Q9o','J9o','T9o',
        ],
        'mixed_freq': {
            'A8o': 60,
            'A7o': 40,
            'A5o': 60,
            'K7o': 50,
            'Q8o': 40,
            'J8o': 40,
            'T8o': 40,
            '98o': 40,
            '95s': 40,
            '84s': 40,
            '73s': 30,
        },
    },

    # BB vs MP: ~42%
    'BB_vs_MP': {
        '3bet_value': ['AA','KK','QQ','JJ','AKs','AKo','AQs'],
        '3bet_bluff': ['A5s','A4s','A3s','A2s'],
        'call': [
            'TT','99','88','77','66','55','44','33','22',
            'AQo','AJs','AJo','ATs','ATo','A9s','A8s','A7s','A6s',
            'KQs','KQo','KJs','KJo','KTs','KTo','K9s','K8s','K7s','K6s','K5s','K4s',
            'QJs','QJo','QTs','QTo','Q9s','Q9o','Q8s','Q7s','Q6s','Q5s',
            'JTs','JTo','J9s','J9o','J8s','J7s','J6s','J5s',
            'T9s','T9o','T8s','T7s','T6s',
            '98s','98o','97s','96s','87s','86s','85s','76s','75s','65s','64s','54s','53s','43s',
            'A9o','K9o','Q8o','J8o','T8o',
        ],
        'mixed_freq': {
            'A8o': 70,
            'A7o': 50,
            'A6o': 30,
            'K8o': 50,
            'Q7o': 30,
            'J7o': 30,
            'T7o': 30,
            '97o': 30,
            '87o': 40,
            '76o': 30,
            '95s': 50,
            '85s': 50,
        },
    },

    # BB vs CO: ~55%
    'BB_vs_CO': {
        '3bet_value': ['AA','KK','QQ','JJ','TT','AKs','AKo','AQs','KQs'],
        '3bet_bluff': ['A5s','A4s','A3s','A2s','KJs'],
        'call': [
            '99','88','77','66','55','44','33','22',
            'AQo','AJs','AJo','ATs','ATo','A9s','A9o','A8s','A8o','A7s','A6s','A5o','A4o','A3o','A2o',
            'KQo','KJo','KTs','KTo','K9s','K9o','K8s','K8o','K7s','K7o','K6s','K5s','K4s','K3s','K2s',
            'QJs','QJo','QTs','QTo','Q9s','Q9o','Q8s','Q8o','Q7s','Q7o','Q6s','Q5s','Q4s',
            'JTs','JTo','J9s','J9o','J8s','J8o','J7s','J7o','J6s','J5s',
            'T9s','T9o','T8s','T8o','T7s','T7o','T6s','T5s',
            '98s','98o','97s','97o','96s','87s','87o','86s','85s','76s','76o','75s','74s','65s','65o','64s','54s','53s','43s',
        ],
        'mixed_freq': {
            'A7o': 80,
            'A6o': 60,
            'K6o': 50,
            'Q6o': 40,
            'J6o': 30,
            'T6o': 30,
            '96o': 30,
            '86o': 30,
            '95s': 60,
            '84s': 50,
            '73s': 40,
            '54o': 30,
        },
    },

    # BB vs BTN: ~66%
    'BB_vs_BTN': {
        '3bet_value': ['AA','KK','QQ','JJ','TT','99','AKs','AKo','AQs','AQo','AJs','KQs','KQo'],
        '3bet_bluff': ['A5s','A4s','A3s','A2s','KJs','KTs','QJs','QTs','JTs','T9s','98s','87s','76s','65s','54s'],
        'call': [
            '88','77','66','55','44','33','22',
            'AJo','ATs','ATo','A9s','A9o','A8s','A8o','A7s','A7o','A6s','A6o','A5o','A4o','A3o','A2o',
            'KJo','KTo','K9s','K9o','K8s','K8o','K7s','K7o','K6s','K6o','K5s','K4s','K3s','K2s',
            'QJo','QTo','Q9s','Q9o','Q8s','Q8o','Q7s','Q7o','Q6s','Q5s','Q4s','Q3s','Q2s',
            'JTo','J9s','J9o','J8s','J8o','J7s','J7o','J6s','J5s','J4s','J3s',
            'T8s','T8o','T7s','T7o','T6s','T5s','T4s',
            '97s','97o','96s','95s','86s','86o','85s','75s','75o','74s','73s','64s','63s','53s','52s','43s','42s','32s',
            'T9o','98o','87o','76o','65o','54o',
        ],
        'mixed_freq': {
            'J2s': 40,
            'T3s': 40,
            'T2s': 30,
            '94s': 40,
            '84s': 50,
            '76o': 60,
            '65o': 60,
            '54o': 50,
            '43o': 30,
        },
    },

    # BB vs SB: ~72% (siempre con descuento + posición rara)
    'BB_vs_SB': {
        '3bet_value': ['AA','KK','QQ','JJ','TT','99','88','AKs','AKo','AQs','AQo','AJs','AJo','ATs','KQs','KQo','KJs'],
        '3bet_bluff': ['A5s','A4s','A3s','A2s','KTs','K9s','QJs','QTs','JTs','T9s','98s','87s','76s','65s','54s'],
        'call': [
            '77','66','55','44','33','22',
            'ATo','A9s','A9o','A8s','A8o','A7s','A7o','A6s','A6o','A5o','A4o','A3o','A2o',
            'KJo','KTo','K9o','K8s','K8o','K7s','K7o','K6s','K6o','K5s','K5o','K4s','K3s','K2s',
            'QJo','QTo','Q9s','Q9o','Q8s','Q8o','Q7s','Q7o','Q6s','Q6o','Q5s','Q5o','Q4s','Q3s','Q2s',
            'JTo','J9s','J9o','J8s','J8o','J7s','J7o','J6s','J5s','J4s','J3s','J2s',
            'T8s','T8o','T7s','T7o','T6s','T6o','T5s','T4s','T3s','T2s',
            '97s','97o','96s','96o','95s','86s','86o','85s','85o','84s','75s','74s','73s','64s','63s','53s','52s','43s','42s','32s',
            'T9o','98o','87o','76o','65o','54o','43o',
        ],
        'mixed_freq': {
            'K4o': 60,
            'Q4o': 40,
            'J4o': 30,
            'T9o': 80,
            '83s': 50,
            '72s': 30,
            '62s': 30,
            '53o': 40,
            '52o': 30,
            '42o': 20,
            '32o': 20,
        },
    },
}


# ============================================================
# VS_3BET - Hero abrió, le 3-betearon
# ============================================================

VS_3BET = {
    # UTG vs MP (cold 4bet relativo a UTG)
    'UTG_vs_MP': {
        '4bet_value': ['AA','KK','QQ','AKs','AKo'],
        '4bet_bluff': ['A5s','A4s'],
        'call': ['JJ','TT','99','88','AQs','AJs','ATs','KQs','KJs','QJs','JTs'],
        'mixed_freq': {'AQo': 50, 'A3s': 30},
    },
    'UTG_vs_CO': {
        '4bet_value': ['AA','KK','QQ','JJ','AKs','AKo'],
        '4bet_bluff': ['A5s','A4s','A3s'],
        'call': ['TT','99','88','77','AQs','AQo','AJs','AJo','ATs','KQs','KJs','QJs','JTs','T9s'],
        'mixed_freq': {},
    },
    'UTG_vs_BTN': {
        '4bet_value': ['AA','KK','QQ','JJ','AKs','AKo'],
        '4bet_bluff': ['A5s','A4s','A3s','A2s','KJs'],
        'call': ['TT','99','88','77','66','AQs','AQo','AJs','ATs','A9s','KQs','KJs','KTs','QJs','QTs','JTs','J9s','T9s','98s','87s','76s'],
        'mixed_freq': {'A8s': 50, '65s': 60},
    },
    'UTG_vs_SB': {
        '4bet_value': ['AA','KK','QQ','JJ','AKs','AKo','AQs'],
        '4bet_bluff': ['A5s','A4s','A3s','A2s'],
        'call': ['TT','99','88','77','66','55','AQo','AJs','AJo','ATs','A9s','KQs','KJs','KTs','QJs','QTs','JTs','J9s','T9s'],
        'mixed_freq': {},
    },
    'UTG_vs_BB': {
        '4bet_value': ['AA','KK','QQ','JJ','TT','AKs','AKo','AQs'],
        '4bet_bluff': ['A5s','A4s','A3s','A2s','KJs','KTs'],
        'call': ['99','88','77','66','55','AQo','AJs','AJo','ATs','A9s','KQs','KQo','KJs','KTs','QJs','QTs','JTs','J9s','T9s','98s'],
        'mixed_freq': {'AQo': 40},
    },

    # MP vs others
    'MP_vs_CO': {
        '4bet_value': ['AA','KK','QQ','JJ','AKs','AKo'],
        '4bet_bluff': ['A5s','A4s'],
        'call': ['TT','99','88','77','AQs','AQo','AJs','AJo','ATs','KQs','KJs','QJs','JTs','T9s','98s'],
        'mixed_freq': {'A3s': 30},
    },
    'MP_vs_BTN': {
        '4bet_value': ['AA','KK','QQ','JJ','AKs','AKo'],
        '4bet_bluff': ['A5s','A4s','A3s','KJs'],
        'call': ['TT','99','88','77','66','AQs','AQo','AJs','AJo','ATs','A9s','KQs','KJs','KTs','QJs','QTs','JTs','J9s','T9s','98s','87s','76s'],
        'mixed_freq': {'AQo': 40},
    },
    'MP_vs_SB': {
        '4bet_value': ['AA','KK','QQ','JJ','AKs','AKo','AQs'],
        '4bet_bluff': ['A5s','A4s','A3s'],
        'call': ['TT','99','88','77','66','AQo','AJs','AJo','ATs','A9s','KQs','KJs','KTs','QJs','QTs','JTs','J9s','T9s','98s'],
        'mixed_freq': {'AQo': 40},
    },
    'MP_vs_BB': {
        '4bet_value': ['AA','KK','QQ','JJ','AKs','AKo','AQs'],
        '4bet_bluff': ['A5s','A4s','A3s','A2s'],
        'call': ['TT','99','88','77','66','55','AQo','AJs','AJo','ATs','A9s','KQs','KQo','KJs','KTs','QJs','QTs','JTs','J9s','T9s','98s'],
        'mixed_freq': {'AQo': 50},
    },

    # CO vs others
    'CO_vs_BTN': {
        '4bet_value': ['AA','KK','QQ','JJ','AKs','AKo','AQs'],
        '4bet_bluff': ['A5s','A4s','A3s','A2s','KJs'],
        'call': ['TT','99','88','77','66','AQo','AJs','AJo','ATs','A9s','KQs','KQo','KJs','KTs','QJs','QTs','JTs','J9s','T9s','98s','87s','76s'],
        'mixed_freq': {'AQo': 50, 'A8s': 70},
    },
    'CO_vs_SB': {
        '4bet_value': ['AA','KK','QQ','JJ','AKs','AKo','AQs'],
        '4bet_bluff': ['A5s','A4s','A3s','KJs'],
        'call': ['TT','99','88','77','AQo','AJs','AJo','ATs','KQs','KQo','QJs','JTs','T9s','98s'],
        'mixed_freq': {'AQo': 50},
    },
    'CO_vs_BB': {
        '4bet_value': ['AA','KK','QQ','JJ','AKs','AKo','AQs'],
        '4bet_bluff': ['A5s','A4s','A3s','KJs'],
        'call': ['TT','99','88','77','66','AQo','AJs','AJo','ATs','KQs','KQo','QJs','JTs','T9s','98s'],
        'mixed_freq': {'AQo': 60},
    },

    # BTN vs others
    'BTN_vs_SB': {
        '4bet_value': ['AA','KK','QQ','JJ','AKs','AKo','AQs'],
        '4bet_bluff': ['A5s','A4s','A3s','A2s','KJs'],
        'call': ['TT','99','88','77','AJs','AJo','ATs','KQs','KQo','QJs','JTs','T9s','98s','87s'],
        'mixed_freq': {
            'AQo': 50,  # 50% 4bet, 50% call
            'KJo': 50,
            'KTo': 30,
        },
    },
    'BTN_vs_BB': {
        '4bet_value': ['AA','KK','QQ','JJ','AKs','AKo','AQs'],
        '4bet_bluff': ['A5s','A4s','A3s','A2s','KJs','KTs'],
        'call': ['TT','99','88','77','66','AJs','AJo','ATs','KQs','KQo','QJs','JTs','T9s','98s','87s'],
        'mixed_freq': {
            'AQo': 60,  # 60% 4bet, 40% call
            'KJo': 60,
            'QJo': 40,
        },
    },

    # SB vs BB
    'SB_vs_BB': {
        '4bet_value': ['AA','KK','QQ','JJ','TT','AKs','AKo','AQs'],
        '4bet_bluff': ['A5s','A4s','A3s','A2s','KJs','KTs','QJs'],
        'call': ['99','88','77','66','AJs','AJo','ATs','KQs','KQo','JTs','T9s','98s'],
        'mixed_freq': {
            'AQo': 60,  # 60% 4bet, 40% call
            'KJo': 50,
        },
    },
}


# ============================================================
# VS_4BET - Hero 3-beteo, le 4-betearon
# ============================================================

VS_4BET = {
    # vs 4-bet desde IP normalmente. Hero estaba defending del IP/closer.
    # 5-bet jam con value puro + algunos bluffs con blockers
    'MP_vs_UTG': {
        '5bet_jam': ['AA','KK','QQ','AKs'],
        'call': ['JJ','AKo'],
        'fold_rest': True,
        'mixed_freq': {'AKo': 50},
    },
    'CO_vs_UTG': {
        '5bet_jam': ['AA','KK','QQ','AKs'],
        'call': ['JJ','TT','AKo'],
        'fold_rest': True,
        'mixed_freq': {'AKo': 60},
    },
    'CO_vs_MP': {
        '5bet_jam': ['AA','KK','QQ','AKs','AKo'],
        'call': ['JJ','TT','AQs'],
        'fold_rest': True,
        'mixed_freq': {},
    },
    'BTN_vs_UTG': {
        '5bet_jam': ['AA','KK','QQ','AKs'],
        'call': ['JJ','TT','AKo','AQs'],
        'fold_rest': True,
        'mixed_freq': {'AKo': 60},
    },
    'BTN_vs_MP': {
        '5bet_jam': ['AA','KK','QQ','AKs','AKo'],
        'call': ['JJ','TT','99','AQs'],
        'fold_rest': True,
        'mixed_freq': {},
    },
    'BTN_vs_CO': {
        '5bet_jam': ['AA','KK','QQ','AKs','AKo'],
        'call': ['JJ','TT','99','AQs','AQo'],
        'fold_rest': True,
        'mixed_freq': {},
    },
    'SB_vs_UTG': {
        '5bet_jam': ['AA','KK','AKs'],
        'call': ['QQ','JJ','AKo'],
        'fold_rest': True,
        'mixed_freq': {'AKo': 70},
    },
    'SB_vs_MP': {
        '5bet_jam': ['AA','KK','QQ','AKs','AKo'],
        'call': ['JJ','TT'],
        'fold_rest': True,
        'mixed_freq': {},
    },
    'SB_vs_CO': {
        '5bet_jam': ['AA','KK','QQ','AKs','AKo'],
        'call': ['JJ','TT','99','AQs'],
        'fold_rest': True,
        'mixed_freq': {},
    },
    'SB_vs_BTN': {
        '5bet_jam': ['AA','KK','QQ','JJ','AKs','AKo'],
        'call': ['TT','99','AQs','AQo'],
        'fold_rest': True,
        'mixed_freq': {},
    },
    'BB_vs_UTG': {
        '5bet_jam': ['AA','KK','AKs'],
        'call': ['QQ','JJ','AKo'],
        'fold_rest': True,
        'mixed_freq': {'AKo': 70},
    },
    'BB_vs_MP': {
        '5bet_jam': ['AA','KK','QQ','AKs','AKo'],
        'call': ['JJ','TT'],
        'fold_rest': True,
        'mixed_freq': {},
    },
    'BB_vs_CO': {
        '5bet_jam': ['AA','KK','QQ','AKs','AKo'],
        'call': ['JJ','TT','99','AQs'],
        'fold_rest': True,
        'mixed_freq': {},
    },
    'BB_vs_BTN': {
        '5bet_jam': ['AA','KK','QQ','JJ','AKs','AKo'],
        'call': ['TT','99','AQs','AQo'],
        'fold_rest': True,
        'mixed_freq': {},
    },
    'BB_vs_SB': {
        '5bet_jam': ['AA','KK','QQ','JJ','AKs','AKo','AQs'],
        'call': ['TT','99','88','AQo'],
        'fold_rest': True,
        'mixed_freq': {},
    },
}


# ============================================================
# SQUEEZE - 3-bet con caller intermedio
# ============================================================
# Posiciones que pueden squeezear:
# - MP: vs UTG open (con caller en MP+ es raro porque MP no está actuado todavía,
#       pero si hay caller del UTG raise... no aplica, MP actúa antes que caller)
#   En 6-max realista, MP raramente squeezea porque actúa pre-callers
# - CO: vs UTG/MP opens si hubo cold-call de MP o CO
# - BTN: vs UTG/MP/CO opens con cold-caller(s)
# - SB: vs cualquier open con cold-caller(s)
# - BB: vs cualquier open con cold-caller(s)
#
# Los squeezes son polarizados: value premium (raise) + bluffs con blockers (raise) + el resto fold.

SQUEEZE = {
    # ============================================================
    # SB squeezes (1-2 callers, SB actúa después de los blinds)
    # ============================================================
    'SB_squeeze_vs_UTG':  {
        'value': ['AA','KK','QQ','JJ','AKs','AKo','AQs'],
        'bluff': ['A5s','A4s'],
        'mixed_freq': {'AQo': 40},
    },
    'SB_squeeze_vs_MP':   {
        'value': ['AA','KK','QQ','JJ','AKs','AKo','AQs'],
        'bluff': ['A5s','A4s','A3s'],
        'mixed_freq': {'AQo': 50},
    },
    'SB_squeeze_vs_CO':   {
        'value': ['AA','KK','QQ','JJ','TT','AKs','AKo','AQs','AQo','KQs'],
        'bluff': ['A5s','A4s','A3s','KJs'],
        'mixed_freq': {'AJs': 60},
    },
    'SB_squeeze_vs_BTN':  {
        'value': ['AA','KK','QQ','JJ','TT','99','AKs','AKo','AQs','AQo','AJs','KQs'],
        'bluff': ['A5s','A4s','A3s','A2s','KJs','KTs','QJs'],
        'mixed_freq': {'AJo': 50, 'KQo': 50},
    },

    # ============================================================
    # BB squeezes (todos los openers + cold-caller, BB es último)
    # ============================================================
    'BB_squeeze_vs_UTG':  {
        'value': ['AA','KK','QQ','JJ','AKs','AKo','AQs'],
        'bluff': ['A5s','A4s','A3s'],
        'mixed_freq': {'AQo': 50, 'TT': 50},
    },
    'BB_squeeze_vs_MP':   {
        'value': ['AA','KK','QQ','JJ','AKs','AKo','AQs','KQs'],
        'bluff': ['A5s','A4s','A3s','KJs'],
        'mixed_freq': {'AQo': 60, 'TT': 50},
    },
    'BB_squeeze_vs_CO':   {
        'value': ['AA','KK','QQ','JJ','TT','AKs','AKo','AQs','KQs'],
        'bluff': ['A5s','A4s','A3s','A2s','KJs'],
        'mixed_freq': {'AQo': 70, 'AJs': 60},
    },
    'BB_squeeze_vs_BTN':  {
        'value': ['AA','KK','QQ','JJ','TT','99','AKs','AKo','AQs','AQo','AJs','KQs'],
        'bluff': ['A5s','A4s','A3s','A2s','KJs','KTs','QJs','JTs'],
        'mixed_freq': {'AJo': 60, 'KQo': 60, 'QTs': 50},
    },
    'BB_squeeze_vs_SB':   {
        # SB cold-call vs un open inicial es raro pero existe (limp-call)
        'value': ['AA','KK','QQ','JJ','TT','99','88','AKs','AKo','AQs','AQo','AJs','KQs'],
        'bluff': ['A5s','A4s','A3s','A2s','KJs','KTs','QJs','JTs','T9s','98s'],
        'mixed_freq': {'AJo': 70, 'KQo': 70, '77': 60},
    },

    # ============================================================
    # BTN squeezes (vs UTG/MP/CO open + caller anterior al BTN)
    # ============================================================
    'BTN_squeeze_vs_UTG': {
        # UTG opened + alguien calleó (MP o CO). BTN squeezea desde late.
        'value': ['AA','KK','QQ','JJ','AKs','AKo','AQs'],
        'bluff': ['A5s','A4s','A3s'],
        'mixed_freq': {'AQo': 50, 'TT': 60, 'KQs': 70},
    },
    'BTN_squeeze_vs_MP':  {
        'value': ['AA','KK','QQ','JJ','AKs','AKo','AQs','KQs'],
        'bluff': ['A5s','A4s','A3s','KJs'],
        'mixed_freq': {'AQo': 60, 'TT': 70, 'AJs': 60},
    },
    'BTN_squeeze_vs_CO':  {
        'value': ['AA','KK','QQ','JJ','TT','AKs','AKo','AQs','AQo','KQs'],
        'bluff': ['A5s','A4s','A3s','A2s','KJs','QJs'],
        'mixed_freq': {'AJs': 70, 'AJo': 50, '99': 60},
    },

    # ============================================================
    # CO squeezes (vs UTG/MP open + caller)
    # ============================================================
    'CO_squeeze_vs_UTG':  {
        # UTG abrió, MP calleó. CO actúa con un cold-caller adelante.
        'value': ['AA','KK','QQ','JJ','AKs','AKo','AQs'],
        'bluff': ['A5s','A4s'],
        'mixed_freq': {'AQo': 40, 'TT': 50},
    },
    'CO_squeeze_vs_MP':   {
        # MP abrió, LJ/UTG calleó (poco común pero pasa).
        'value': ['AA','KK','QQ','JJ','AKs','AKo','AQs','AQo'],
        'bluff': ['A5s','A4s','A3s'],
        'mixed_freq': {'TT': 60, 'KQs': 70},
    },

    # ============================================================
    # MP squeeze (raro: solo si UTG open + alguien calleó antes de MP)
    # En 6-max esto NO PUEDE PASAR porque MP actúa después solo de UTG.
    # Si UTG abre, MP es el siguiente. No hay caller intermedio posible.
    # Por lo tanto MP_squeeze_vs_UTG NO existe en 6-max.
    # ============================================================
}
