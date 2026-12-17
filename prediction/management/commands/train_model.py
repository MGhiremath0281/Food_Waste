from django.core.management.base import BaseCommand, CommandError

from prediction.ml.train import TrainingError, train_model


class Command(BaseCommand):
    help = "(Re)train the demand model and print MAE / RMSE / R2 against the 7-day moving average."

    def add_arguments(self, parser):
        parser.add_argument("--estimators", type=int, default=200)

    def handle(self, *args, **opts):
        try:
            run = train_model(n_estimators=opts["estimators"])
        except TrainingError as exc:
            raise CommandError(str(exc))
        w = self.stdout.write
        w(f"Train: {run.n_train} rows ({run.train_start} -> {run.train_end})")
        w(f"Test : {run.n_test} rows ({run.test_start} -> {run.test_end})  [time-based split]")
        w(f"{'':22}{'MAE':>9}{'RMSE':>9}{'R2':>9}")
        w(f"{'Random Forest':22}{run.rf_mae:9.3f}{run.rf_rmse:9.3f}{run.rf_r2:9.3f}")
        w(f"{'7-day moving average':22}{run.base_mae:9.3f}{run.base_rmse:9.3f}{run.base_r2:9.3f}")
        w(f"MAE improvement over baseline: {run.mae_improvement_pct:.1f}%")
        if run.includes_synthetic:
            w(self.style.WARNING("NOTE: training data includes SYNTHETIC rows."))
        w(self.style.SUCCESS(f"Saved model to {run.artifact_path}"))
