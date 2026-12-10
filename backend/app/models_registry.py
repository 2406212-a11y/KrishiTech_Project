"""Imports every model module so Base.metadata is complete (used by Alembic and tests)."""

from app.core import models as _core  # noqa: F401  (naming convention)
from app.jobs import models as _jobs  # noqa: F401
from app.modules.ai_news import models as _ai_news  # noqa: F401
from app.modules.crops import models as _crops  # noqa: F401
from app.modules.farms import models as _farms  # noqa: F401
from app.modules.identity import models as _identity  # noqa: F401
from app.modules.market import models as _market  # noqa: F401
from app.modules.media import models as _media  # noqa: F401
from app.modules.notifications import models as _notifications  # noqa: F401
from app.modules.platform import models as _platform  # noqa: F401
from app.modules.procurement import models as _procurement  # noqa: F401
from app.modules.reference import models as _reference  # noqa: F401
from app.modules.weather_iot import models as _weather_iot  # noqa: F401
from app.modules.whatsapp import models as _whatsapp  # noqa: F401
