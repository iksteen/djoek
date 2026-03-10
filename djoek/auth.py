import asyncio
import json
from collections.abc import Awaitable, Mapping, MutableMapping
from math import inf
from typing import Annotated, Any

import httpx
import jose.jws
import jose.jwt
from cachetools import TTLCache
from fastapi import Depends, HTTPException
from fastapi.openapi.models import OAuthFlowImplicit, OAuthFlows
from fastapi.security import OAuth2
from peewee_async import Manager
from starlette.datastructures import URL
from starlette.status import HTTP_403_FORBIDDEN

from djoek import settings
from djoek.models import User, get_manager

AUTHORIZATION_PARTS = 2


class AuthenticationError(Exception):
    @classmethod
    def unsupported_token(cls) -> "AuthenticationError":
        return cls("unsupported token")

    @classmethod
    def key_not_found(cls) -> "AuthenticationError":
        return cls("key not found")

    @classmethod
    def invalid_token_or_signature(cls) -> "AuthenticationError":
        return cls("invalid token or signature")

    @classmethod
    def invalid_client(cls) -> "AuthenticationError":
        return cls("invalid client")

    @classmethod
    def m2m_not_configured(cls) -> "AuthenticationError":
        return cls("m2m authentication not configured")

    @classmethod
    def missing_sub(cls) -> "AuthenticationError":
        return cls("missing sub")

    @classmethod
    def missing_userinfo(cls) -> "AuthenticationError":
        return cls("missing userinfo")

    @classmethod
    def userinfo_sub_mismatch(cls) -> "AuthenticationError":
        return cls("userinfo sub mismatch")

    @classmethod
    def no_auth_provided(cls) -> "AuthenticationError":
        return cls("no authentication provided")

    @classmethod
    def invalid_auth_header(cls) -> "AuthenticationError":
        return cls("invalid authorization header")

    @classmethod
    def invalid_token(cls) -> "AuthenticationError":
        return cls("invalid token")

    @classmethod
    def unsupported_issuer(cls) -> "AuthenticationError":
        return cls("unsupported issuer")


class Authenticator:
    _keyset_future: Awaitable[dict[str, Any]] | None
    _userinfo_cache: MutableMapping[str, Awaitable[dict[str, Any]]]

    def __init__(self) -> None:
        self._keyset_future = None
        self._userinfo_cache = TTLCache(inf, 3600)

    async def get_keys(self, *, force: bool = False) -> dict[str, Any]:
        loop = asyncio.get_event_loop()

        if self._keyset_future is not None and not force:
            return await self._keyset_future
        self._keyset_future = loop.create_future()

        try:
            async with httpx.AsyncClient() as client:
                r = await client.get(
                    f"https://{settings.AUTH0_DOMAIN}/.well-known/jwks.json"
                )
            r.raise_for_status()

            keyset_data = r.json()

            keyset = {
                key["kid"]: json.dumps(key, sort_keys=True)
                for key in keyset_data["keys"]
                if key["use"] == "sig" and key["kty"] == "RSA" and key["alg"] == "RS256"
            }
            self._keyset_future.set_result(keyset)
        except Exception as e:
            f, self._keyset_future = self._keyset_future, None
            f.set_exception(e)
            raise
        return keyset

    async def get_userinfo(self, auth_header: str, sub: str) -> dict[str, Any]:
        loop = asyncio.get_event_loop()

        userinfo: dict[str, Any]

        f_userinfo = self._userinfo_cache.get(sub)
        if f_userinfo is not None:
            userinfo = await f_userinfo
            return userinfo

        f_userinfo = self._userinfo_cache[sub] = loop.create_future()
        try:
            async with httpx.AsyncClient() as client:
                r = await client.get(
                    f"https://{settings.AUTH0_DOMAIN}/userinfo",
                    headers={"Authorization": auth_header},
                )
            r.raise_for_status()
            userinfo = r.json()
        except Exception as e:
            f_userinfo.set_exception(e)
            del self._userinfo_cache[sub]
            raise

        f_userinfo.set_result(userinfo)
        return userinfo

    async def _verify_auth0_token(
        self, token: str, token_header: Mapping[str, Any]
    ) -> dict[str, Any]:
        if (
            token_header.get("typ") != "JWT"
            or token_header.get("alg") != "RS256"
            or "kid" not in token_header
        ):
            raise AuthenticationError.unsupported_token()

        key_id = token_header["kid"]

        keyset = await self.get_keys()
        key = keyset.get(key_id)
        if key is None:
            keyset = await self.get_keys(force=True)
            key = keyset.get(key_id)
            if key is None:
                raise AuthenticationError.key_not_found()

        try:
            decoded_token: dict[str, Any] = jose.jwt.decode(
                token,
                key,
                algorithms=["RS256"],
                audience=settings.AUTH0_AUDIENCE,
                issuer=settings.AUTH0_ISSUER,
            )
        except (jose.JWTError, ValueError) as err:
            raise AuthenticationError.invalid_token_or_signature() from err

        if decoded_token.get("azp") not in settings.AUTH0_PARTIES:
            raise AuthenticationError.invalid_client()

        decoded_token["_auth_scheme"] = "auth0"
        return decoded_token

    def _verify_m2m_token(
        self, token: str, token_header: Mapping[str, Any]
    ) -> dict[str, Any]:
        if token_header.get("alg") != "HS256":
            raise AuthenticationError.unsupported_token()
        if not settings.M2M_SHARED_SECRET:
            raise AuthenticationError.m2m_not_configured()

        decode_kwargs: dict[str, Any] = {
            "algorithms": ["HS256"],
            "audience": settings.M2M_AUDIENCE,
        }

        try:
            decoded_token: dict[str, Any] = jose.jwt.decode(
                token,
                settings.M2M_SHARED_SECRET,
                issuer=settings.M2M_ISSUER,
                **decode_kwargs,
            )
        except (jose.JWTError, ValueError) as err:
            raise AuthenticationError.invalid_token_or_signature() from err

        sub = decoded_token.get("sub")
        userinfo = decoded_token.get("userinfo")
        if not isinstance(sub, str) or not sub:
            raise AuthenticationError.missing_sub()
        if not isinstance(userinfo, Mapping):
            raise AuthenticationError.missing_userinfo()

        normalized_userinfo = dict(userinfo)
        token_userinfo_sub = normalized_userinfo.get("sub")
        if token_userinfo_sub is not None and token_userinfo_sub != sub:
            raise AuthenticationError.userinfo_sub_mismatch()
        normalized_userinfo["sub"] = sub

        decoded_token = dict(decoded_token)
        decoded_token["userinfo"] = normalized_userinfo
        decoded_token["_auth_scheme"] = "m2m"
        return decoded_token

    async def verify(self, auth_header: str | None) -> dict[str, Any]:
        if auth_header is None:
            raise AuthenticationError.no_auth_provided()

        parts = auth_header.split()
        if len(parts) != AUTHORIZATION_PARTS or parts[0] != "Bearer":
            raise AuthenticationError.invalid_auth_header()

        token = parts[1]
        try:
            token_header = jose.jws.get_unverified_header(token)
        except jose.JWSError as err:
            raise AuthenticationError.invalid_token() from err

        try:
            token_claims = jose.jwt.get_unverified_claims(token)
        except jose.JWTError as err:
            raise AuthenticationError.invalid_token() from err

        issuer = token_claims.get("iss")
        if issuer == settings.M2M_ISSUER:
            return self._verify_m2m_token(token, token_header)
        if issuer == settings.AUTH0_ISSUER:
            return await self._verify_auth0_token(token, token_header)

        raise AuthenticationError.unsupported_issuer()


authenticator = Authenticator()

oauth2_scheme = OAuth2(
    flows=OAuthFlows(
        implicit=OAuthFlowImplicit(
            authorizationUrl=str(
                URL(f"https://{settings.AUTH0_DOMAIN}/authorize").include_query_params(
                    audience=settings.AUTH0_AUDIENCE
                )
            )
        )
    ),
    auto_error=False,
)

AuthHeaderDep = Annotated[str | None, Depends(oauth2_scheme)]
ManagerDep = Annotated[Manager, Depends(get_manager)]


async def is_authenticated(auth_header: AuthHeaderDep) -> bool:
    try:
        await authenticator.verify(auth_header)
    except AuthenticationError:
        return False
    else:
        return True


async def require_auth(auth_header: AuthHeaderDep) -> dict[str, Any]:
    try:
        return await authenticator.verify(auth_header)
    except AuthenticationError as err:
        raise HTTPException(HTTP_403_FORBIDDEN, detail=str(err)) from err


AuthTokenDep = Annotated[dict[str, Any], Depends(require_auth)]


async def require_userinfo(
    auth_header: AuthHeaderDep,
    token: AuthTokenDep,
) -> dict[str, Any]:
    if token.get("_auth_scheme") == "m2m":
        userinfo = token.get("userinfo")
        if isinstance(userinfo, dict):
            return userinfo
        raise HTTPException(HTTP_403_FORBIDDEN, detail="missing userinfo")

    if auth_header is None:
        raise HTTPException(
            HTTP_403_FORBIDDEN, detail=str(AuthenticationError.no_auth_provided())
        )

    try:
        return await authenticator.get_userinfo(auth_header, token["sub"])
    except Exception as err:
        raise HTTPException(HTTP_403_FORBIDDEN, detail=str(err)) from err


UserInfoDep = Annotated[dict[str, Any], Depends(require_userinfo)]


async def require_user_id(manager: ManagerDep, userinfo: UserInfoDep) -> int:
    user_id: int = await manager.execute(
        User.insert(sub=userinfo["sub"], profile=userinfo).on_conflict(
            conflict_target=[User.sub], update={User.profile: userinfo}
        )
    )
    return user_id


UserIdDep = Annotated[int, Depends(require_user_id)]


async def require_user(user_id: UserIdDep, manager: ManagerDep) -> User:
    user: User = await manager.get(User, id=user_id)
    return user
