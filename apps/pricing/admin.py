from django.contrib import admin
from .models import PricingPolicy, Promotion

admin.site.register([PricingPolicy, Promotion])
