from django.contrib import admin

from .models import ConsumptionRecord, ModelRun, Prediction, PredictionSetting

admin.site.register(PredictionSetting)
admin.site.register(ConsumptionRecord)
admin.site.register(ModelRun)
admin.site.register(Prediction)
