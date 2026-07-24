"""Perfiles exploit por stake/pool.

No intentan describir a un rival puntual. Son presets conservadores para
ajustar rangos y filtros postflop al pool esperado por nivel.
"""


PROFILES = {
    'gto': {
        'label': 'GTO / neutral',
        'description': 'Rangos base sin sesgo exploit.',
        'preflop_looseness': 1.0,
        'call_station': 1.0,
        'aggression_bluff': 1.0,
        'fold_to_pressure': 1.0,
    },
    'nl2_loose_passive': {
        'label': 'NL2 loose-passive',
        'description': 'Pool amplio, paga demasiado y bluffea poco.',
        'preflop_looseness': 1.35,
        'call_station': 1.30,
        'aggression_bluff': 0.55,
        'fold_to_pressure': 0.75,
    },
    'nl5_loose_passive': {
        'label': 'NL5 loose-passive',
        'description': 'Pool amplio y bastante pagador; agresión más value-heavy.',
        'preflop_looseness': 1.25,
        'call_station': 1.22,
        'aggression_bluff': 0.65,
        'fold_to_pressure': 0.82,
    },
    'nl10_balanced': {
        'label': 'NL10 reg-ish',
        'description': 'Pool algo más disciplinado; sigue habiendo calls de más.',
        'preflop_looseness': 1.08,
        'call_station': 1.08,
        'aggression_bluff': 0.85,
        'fold_to_pressure': 0.95,
    },
}


def profile_for_stake(bb: float = None) -> dict:
    """Devuelve el perfil default para el stake de la mano."""
    if bb is None:
        return PROFILES['gto'] | {'key': 'gto'}
    if bb <= 0.02 + 1e-9:
        return PROFILES['nl2_loose_passive'] | {'key': 'nl2_loose_passive'}
    if bb <= 0.05 + 1e-9:
        return PROFILES['nl5_loose_passive'] | {'key': 'nl5_loose_passive'}
    if bb <= 0.10 + 1e-9:
        return PROFILES['nl10_balanced'] | {'key': 'nl10_balanced'}
    return PROFILES['gto'] | {'key': 'gto'}

