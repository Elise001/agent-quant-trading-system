from app.tasks.celery_app import celery_app

celery_app.conf.beat_schedule = {}
