FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    OMP_NUM_THREADS=1 \
    OPENBLAS_NUM_THREADS=1 \
    MKL_NUM_THREADS=1 \
    PORT=8000

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

COPY requirements-deploy.txt .
RUN pip install --no-cache-dir -r requirements-deploy.txt

COPY app ./app
COPY src/data_cleaning.py ./src/data_cleaning.py
COPY outputs/models/champion_bundle.joblib ./outputs/models/champion_bundle.joblib
COPY outputs/reports/model_metadata.json ./outputs/reports/model_metadata.json
COPY outputs/reports/sample_dirty_50.csv ./outputs/reports/sample_dirty_50.csv
COPY outputs/figures/05_benchmark_15_models.png ./outputs/figures/05_benchmark_15_models.png
COPY outputs/figures/06_roc_and_confusion_threshold.png ./outputs/figures/06_roc_and_confusion_threshold.png
COPY outputs/figures/07_lift_and_profit_threshold.png ./outputs/figures/07_lift_and_profit_threshold.png
COPY outputs/figures/08_shap_global_importance.png ./outputs/figures/08_shap_global_importance.png
COPY outputs/figures/09_error_and_fairness_audit.png ./outputs/figures/09_error_and_fairness_audit.png
COPY outputs/figures/10_ablation_and_calibration.png ./outputs/figures/10_ablation_and_calibration.png

EXPOSE 8000
CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
