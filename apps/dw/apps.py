from django.apps import AppConfig


class DwConfig(AppConfig):
    """数仓分层（v2.4）：五库 ODS/DIM/DWD/DWS/ADS 构建器，无 ORM 模型（细化 §2）。"""

    name = "apps.dw"
