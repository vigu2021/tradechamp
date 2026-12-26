from typing import Final

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.passwords import password_matches
from app.auth.service import create_admin
from app.core.errors.codes import AppError
from app.users.errors import UserError
from app.users.models import Role
from app.users.service import create_user, find_user_by_email
from tests.support.helpers import FAKE_EMAIL, FAKE_PASSWORD

pytestmark = pytest.mark.anyio

FAKE_PASSWORD_HASH: Final = "fake-password-hash-a41c"


async def test_create_admin_makes_an_admin_whose_password_works(database_session: AsyncSession) -> None:
    admin = await create_admin(database_session, email=FAKE_EMAIL, password=FAKE_PASSWORD)

    assert admin.role is Role.ADMIN
    assert admin.password_hash != FAKE_PASSWORD
    assert await password_matches(FAKE_PASSWORD, admin.password_hash)


async def test_create_admin_never_promotes_an_existing_account(database_session: AsyncSession) -> None:
    await create_user(database_session, email=FAKE_EMAIL, password_hash=FAKE_PASSWORD_HASH, role=Role.VIEWER)

    with pytest.raises(AppError) as raised:
        await create_admin(database_session, email=FAKE_EMAIL.upper(), password=FAKE_PASSWORD)

    assert raised.value.error_code is UserError.EMAIL_TAKEN
    existing_user = await find_user_by_email(database_session, FAKE_EMAIL)
    assert existing_user is not None
    assert existing_user.role is Role.VIEWER
