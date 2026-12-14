# Optimizador de portafolios

API que recibe los retornos diarios de un conjunto de activos y devuelve el portafolio con mayor retorno esperado, sin pasar de un nivel de riesgo ni de un peso máximo por activo.

- **Servicio:** https://barrio.carmorstudio.com/portafolio/
- **Pregunta 2 (arquitectura para producción):** [ARQUITECTURA.md](ARQUITECTURA.md)

```bash
curl -X POST https://barrio.carmorstudio.com/portafolio/optimize-portfolio \
  -F "file=@examples/returns.csv" \
  -F "risk_level=0.15" \
  -F "max_weight=0.25"
```

```json
{"optimal_portfolio": {"SPY US Equity": 0.0, "FTEC US Equity": 0.09181829, "...": 0.0}}
```

## Parámetros

| Campo | Significado |
|---|---|
| `file` | CSV con las fechas (`2025-05-14`) en la primera columna y un ticker por columna. Retornos en decimales (`0.01` es 1 %). Máximo 5 MB. |
| `risk_level` | **Volatilidad anual máxima**, en decimales: `0.15` es 15 %. Se mide sobre los retornos del archivo. |
| `max_weight` | Peso máximo por activo, entre 0 y 1. |

Con `?details=true` la respuesta agrega retorno y volatilidad anuales, si el límite de riesgo quedó activo, las fechas usadas y los avisos.

**Sobre el ejemplo del enunciado** (`risk_level=1.0`, `max_weight=0.15`): 1.0 es 100 % de volatilidad anual, y el activo más volátil (`SOXX`) tiene 37 %. El límite de riesgo no actúa y el resultado es llenar hasta el tope los activos de mayor retorno. Para ver el intercambio entre riesgo y retorno, conviene usar `max_weight=0.25` y probar `risk_level` entre `0.07` y `0.25`.

## Método: Markowitz con límite de riesgo

```
max  μ'w
s.a. √(w'Σw) ≤ risk_level
     Σ wᵢ = 1
     0 ≤ wᵢ ≤ max_weight
```

`μ` es el promedio diario por 252, y `Σ` la covarianza muestral anualizada.

**Por qué este método**

- **Es la traducción literal de la API.** El enunciado pide un riesgo *máximo permitido*: eso es una restricción. Maximizar Sharpe no usaría `risk_level`, y la versión con aversión al riesgo obligaría a traducirlo a un parámetro que no se puede interpretar directamente.
- **Volatilidad anual como riesgo.** Es la medida que un cliente puede comparar con lo que ya conoce. El CVaR describe mejor las pérdidas extremas, pero con 501 días el 5 % peor son unas 25 observaciones, y 1 % apenas 5.
- **Es un problema convexo** (cónico de segundo orden): si hay solución, el óptimo que se encuentra es global. Lo resuelve Clarabel a través de CVXPY; con el archivo del ejemplo tarda milisegundos.
- **El peso máximo también protege del error de estimación.** Markowitz tiende a concentrarse en los activos cuyo retorno pasado fue más alto, que muchas veces es suerte. El tope limita cuánto cuesta esa equivocación.
- **No hace falta corregir μ hacia un promedio común.** Encoger todos los retornos hacia la misma media (Bayes-Stein) es una corrección habitual, pero aquí no cambia los pesos: como suman 1, solo reescala el objetivo. Para mover el resultado harían falta supuestos distintos por activo, como las *views* de Black-Litterman, que el enunciado no entrega.

## Límites que conviene conocer

- **`risk_level` limita el riesgo pasado, no el futuro.** Para medir la diferencia, elegí portafolios con los primeros 250 días (`max_weight=0.25`) y los seguí en los 251 siguientes:

  | `risk_level` | Retorno estimado | Retorno realizado | Volatilidad realizada |
  |---|---|---|---|
  | 0.08 | 20.6 % | 15.8 % | 12.7 % |
  | 0.10 | 25.2 % | 18.0 % | 16.1 % |
  | 0.15 | 33.3 % | 14.1 % | 23.7 % |
  | *Pesos iguales* | | 15.1 % | 18.0 % |

  El límite se superó en todos los casos. El segundo periodo incluye la caída de abril de 2025, que es justo el tipo de evento que la historia anterior no traía. Es una sola partición, así que sirve como advertencia y no como evaluación del modelo. Se repite con `python -m scripts.out_of_sample`.
- **La media histórica es mal pronóstico.** Para clientes reales partiría de retornos de equilibrio y validaría con ventanas móviles antes de fijar el límite de riesgo.
- **El modelo es de un solo periodo** y usa la media aritmética, que favorece a los activos muy volátiles frente a su retorno compuesto.
- **Los retornos del ejemplo parecen ser solo de precio.** `BIL`, un ETF de bonos del Tesoro de corto plazo, aparece con retorno cercano a 0 % y caídas mensuales, que es el patrón de no incluir los pagos que reparte. Eso castiga a los activos que pagan más ingresos (`BIL` y `CEMB`). Con retornos totales el resultado cambiaría, sobre todo a riesgo bajo.
- No considera costos de transacción, impuestos, moneda ni el portafolio actual del cliente.
- Si a un activo le falta el retorno de una fecha, se descarta esa fecha para todos y se avisa en `details`. No se rellena con ceros, porque eso bajaría artificialmente su riesgo.
- Exige más fechas que activos. Con menos, siempre aparece una combinación que parece no tener riesgo.

## Errores

Todos tienen la forma `{"error": {"code": "...", "message": "..."}}`.

- **400**: el archivo o los parámetros no son válidos.
- **413**: el archivo pasa de 5 MB.
- **422**: la petición es válida, pero ningún portafolio cumple. El mensaje dice qué valor mínimo sí funciona.

## Correrlo

```bash
docker build -t portfolio . && docker run -p 8000:8000 portfolio
```

Sin Docker, con Python 3.11 o superior:

```bash
pip install -r requirements-dev.txt
pytest
flask --app app.main run -p 8000
```

El servicio público corre en un VPS con systemd y Caddy; la configuración está en `deploy/`.

Las pruebas revisan que se cumplan las restricciones y comparan el resultado con otro algoritmo (SLSQP de SciPy, con la covarianza explícita). La integración continua corre las pruebas, construye la imagen y hace una petición real al contenedor.

```
app/main.py         HTTP: parámetros, respuesta y errores
app/returns_csv.py  Lectura y validación del CSV
app/optimizer.py    El modelo
scripts/            Medición fuera de la muestra
deploy/             Servicio de systemd y ruta de Caddy
```

Hice el ejercicio con ayuda de IA (Claude), como permite la vacante.
