# Cash Helper

Aplicación local para analizar historiales de manos de GGPoker después de una sesión. Combina parseo de hand histories, persistencia SQLite local y análisis conceptual de decisiones preflop y postflop.

> Uso educativo y de revisión post-sesión. No debe utilizarse como asistencia en tiempo real ni en plataformas que prohíban ese uso.

## Funcionalidades

- Importación de hand histories de GGPoker.
- Dashboard de rendimiento, patrones y leaks recurrentes.
- Análisis preflop contra rangos configurables.
- Evaluaciones postflop conceptuales: textura de board, sizing, pot control y coherencia entre calles.
- GTO Advisor interactivo y herramientas de estudio.
- Almacenamiento local en SQLite: no transmite datos a servicios externos.

## Inicio rápido

Requiere Python 3.9 o superior.

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python -m web.app
```

También se puede ejecutar `start.bat` en Windows. La aplicación queda disponible en `http://127.0.0.1:5000`.

## Privacidad

La base SQLite, los historiales cargados y las imágenes generadas permanecen fuera del repositorio mediante `.gitignore`. Cada instalación crea y conserva esos datos solamente en el equipo local.

## Estructura

```text
analysis/   # Análisis preflop, postflop y patrones
core/       # Modelos, rangos y lógica de dominio
db/         # Persistencia SQLite local
parsing/    # Parser de hand histories de GGPoker
web/        # Aplicación Flask y plantillas HTML
data/       # Configuración de rangos y datos locales ignorados
```

## Limitaciones

El análisis postflop es pedagógico y conceptual; no reemplaza un solver de poker ni ofrece cálculo de equity exacta en todos los spots.

## Licencia

[MIT](LICENSE)
