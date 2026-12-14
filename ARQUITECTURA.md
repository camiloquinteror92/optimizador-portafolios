# Pregunta 2: arquitectura para producción

## La decisión de fondo

Con decenas de activos el cálculo tarda milisegundos; no guarda estado y depende solo de la entrada. Por eso empezaría con **un servicio síncrono en contenedores**, sin colas ni Kubernetes. Lo difícil en producción no es el volumen: es poder explicar, meses después, por qué a un cliente se le recomendó un portafolio.

```
Web / app ──> Backend de Fintual ──> API de optimización ──> PostgreSQL (recomendaciones)
                (login, perfil)       (contenedores)     └─> S3 (retornos versionados)
                                            ▲
Proveedor de datos ──> Proceso diario ──────┘
                       (carga y valida retornos)
```

## Componentes

1. **API (Python, Docker, AWS ECS Fargate detrás de un balanceador).** Es el mismo código de la pregunta 1, en al menos dos zonas, y escala por CPU. El optimizador queda como módulo puro, separado de HTTP, para que el equipo de Inversiones lo use igual en un notebook o en un backtest.
2. **Datos de mercado.** El cliente no debería subir un CSV. Un proceso diario descarga los retornos totales, los valida (huecos, saltos extraños, splits, fechas) y guarda una versión inmutable en S3. La API recibe un `dataset_version` en lugar del archivo. El CSV queda como herramienta interna.
3. **PostgreSQL** guarda cada recomendación: versión de datos, versión del modelo, parámetros, pesos y fecha. Con eso cualquier resultado se puede reproducir y auditar.
4. **Backend y frontend.** El cliente nunca ve `risk_level`: ve su perfil de riesgo, y el backend lo traduce. La API de optimización no queda expuesta a internet; la consume el backend, que ya maneja el login y los límites de uso.
5. **Trabajos por lotes.** Recalcular los portafolios de todos los clientes o correr backtests va por una cola (SQS con workers de la misma imagen), para no competir con las peticiones en vivo. La agregaría cuando exista ese caso, no antes.

## Despliegue

- **CI/CD con GitHub Actions:** pruebas, imagen, ambiente de staging y producción. El despliegue es gradual y, si fallan las alarmas, ECS vuelve solo a la versión anterior.
- **Infraestructura con Terraform**, y credenciales en Secrets Manager.
- **Un cambio de modelo no se publica igual que un cambio de código.** Primero corre en paralelo con el actual sobre los mismos datos. Inversiones revisa cuánto cambian los pesos y cuánta rotación provocaría antes de aprobarlo.

## Monitoreo

- **Servicio:** latencia p95, tasa de errores y saturación, con alertas.
- **Modelo:** problemas sin solución, tiempo del solver, concentración y cambio de los pesos de un día al otro.
- **Datos:** retraso de la carga diaria y activos con retornos faltantes. Si la carga falla, se sigue con la última versión válida y se avisa.

## Por qué estas decisiones

- **Fargate y no Kubernetes:** para un servicio sin estado da escalado y despliegues sin administrar un clúster. Si Fintual ya opera uno, lo pondría ahí: vale más seguir la plataforma del equipo que mi preferencia.
- **Contenedores y no Lambda:** las librerías numéricas pesan y el arranque en frío se notaría en la pantalla del cliente. Lambda sería razonable si el uso fuera esporádico.
- **Sin caché al comienzo:** recalcular cuesta milisegundos. Guardar el resultado sirve para auditar, no para ir más rápido.
