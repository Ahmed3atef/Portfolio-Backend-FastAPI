from sqlalchemy import BigInteger, Identity
from sqlalchemy.orm import Mapped, mapped_column


class IdMixin:
    # BY DEFAULT identity: new rows get generated ids, while the one-time copy
    # from Django can still insert the original ids explicitly.
    id: Mapped[int] = mapped_column(
        BigInteger,
        Identity(always=False),
        primary_key=True,
        sort_order=-1,  # keep `id` as the first column
    )
