"""Rutas de autenticacion (docs/03-api.md §1.1)."""

from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response, status

from erp.config import get_settings
from erp.modules.core import auth_service
from erp.modules.core.schemas import (
    LoginIn,
    MeOut,
    PasswordChangeIn,
    PasswordForgotIn,
    PasswordResetIn,
    SwitchCompanyIn,
)
from erp.shared.errors import AppError
from erp.shared.mailer import send_mail
from erp.shared.rate_limit import client_ip, rate_limit_auth, rate_limit_demo, valid_ip
from erp.shared.security import (
    DbSession,
    Principal,
    authenticated,
    clear_session_cookies,
    public,
    set_session_cookies,
)

router = APIRouter(prefix="/auth", tags=["auth"])
Authed = Annotated[Principal, Depends(authenticated())]


@router.post(
    "/login",
    response_model=MeOut,
    dependencies=[Depends(public), Depends(rate_limit_auth)],
    summary="Iniciar sesion",
)
def login(body: LoginIn, request: Request, response: Response, db: DbSession) -> MeOut:
    token, me = auth_service.login(
        db,
        body.email,
        body.password,
        ip=valid_ip(client_ip(request)),
        user_agent=request.headers.get("user-agent"),
        request_id=getattr(request.state, "request_id", None),
    )
    max_age = get_settings().session_absolute_hours * 3600
    set_session_cookies(response, token, max_age)
    return me


@router.post(
    "/demo",
    response_model=MeOut,
    dependencies=[Depends(public), Depends(rate_limit_demo)],
    summary="Iniciar una sesion de demostracion de solo lectura (sin credenciales)",
    description="Solo si `DEMO_ENABLED=true` (si no, 404). Crea una sesion del usuario demo en la empresa demo, de solo "
    "lectura y con caducidad corta (`DEMO_SESSION_HOURS`). Devuelve lo mismo que el login y las mismas cookies.",
    responses={503: {"description": "La empresa demo aun no esta lista (se esta sembrando)"}},
)
def demo_login(request: Request, response: Response, db: DbSession) -> MeOut:
    s = get_settings()
    if not s.demo_enabled:
        raise AppError(404, "NOT_FOUND", "No encontrado")
    try:
        token, me, max_age = auth_service.login_demo(
            db,
            ip=valid_ip(client_ip(request)),
            user_agent=request.headers.get("user-agent"),
            request_id=getattr(request.state, "request_id", None),
        )
    except auth_service.DemoNotReady:
        raise AppError(
            503, "DEMO_NOT_READY", "La demostracion se esta preparando; vuelve a intentarlo en un minuto"
        ) from None
    set_session_cookies(response, token, max_age)
    return me


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT, summary="Cerrar sesion")
def logout(p: Authed) -> Response:
    auth_service.logout(p)
    resp = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_session_cookies(resp)
    return resp


@router.get("/me", response_model=MeOut, summary="Usuario, empresa activa y permisos")
def me(p: Authed) -> MeOut:
    return auth_service.me_for(p)


@router.post("/session/company", response_model=MeOut, summary="Cambiar la empresa activa")
def switch_company(body: SwitchCompanyIn, p: Authed) -> MeOut:
    return auth_service.switch_company(p, body.company_id)


@router.post("/password/change", status_code=status.HTTP_204_NO_CONTENT, summary="Cambiar la contrasena propia")
def change_password(body: PasswordChangeIn, p: Authed) -> Response:
    auth_service.change_password(p, body.current_password, body.new_password)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/password/forgot",
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[Depends(public), Depends(rate_limit_auth)],
    summary="Solicitar enlace de recuperacion (responde 202 siempre)",
)
def forgot_password(body: PasswordForgotIn, db: DbSession, background: BackgroundTasks) -> Response:
    target = auth_service.forgot_password(db, body.email.strip().lower())
    if target and get_settings().smtp_enabled:
        email, url = target
        background.add_task(send_mail, email, "Restablecer contrasena", f"Usa este enlace (caduca en 1 hora):\n{url}\n")
    return Response(status_code=status.HTTP_202_ACCEPTED)


@router.post(
    "/password/reset",
    status_code=status.HTTP_204_NO_CONTENT,
    dependencies=[Depends(public)],
    summary="Fijar nueva contrasena con el token recibido",
)
def reset_password(body: PasswordResetIn, db: DbSession) -> Response:
    auth_service.reset_password(db, body.token, body.new_password)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
