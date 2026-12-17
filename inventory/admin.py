from django.contrib import admin

from .models import FoodItem, Ingredient

admin.site.register(FoodItem)
admin.site.register(Ingredient)
