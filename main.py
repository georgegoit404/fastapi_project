from fastapi import FastAPI, HTTPException, Depends, Request, Cookie,File,Form,status,UploadFile
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, Response, RedirectResponse
from httpcore import request
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from models import ServiceRecord, User, Base, Users_in_telegram, async_session, engine, Problem, AdminResponse
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
import jwt
from datetime import datetime, timedelta
import bcrypt
import secrets
import string
import asyncio


SECRET_KEY = 'kW!8729ew95P$be5j532#8Qlv;3&5tJ3'
ALGORITHM = "HS256"

app = FastAPI()
app.mount("/static", StaticFiles(directory="static"), name="static")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="token")

templates = Jinja2Templates(directory='templates')

async def get_session():
    async with async_session() as session:
        yield session


@app.exception_handler(Exception)
async def internal_server_error_handler(request: Request, exc: Exception):
    return templates.TemplateResponse(
        "500.html",
        {"request": request, "detail": "Упс! Щось пішло не так..."},
        status_code=500
    )


@app.exception_handler(404)
async def not_found_error_handler(request: Request, exc):
    return templates.TemplateResponse(
        "404.html",
        {"request": request},
        status_code=404
    )


def get_current_user(access_token: str = Cookie(None)):
    if not access_token:
        raise HTTPException(status_code=401, detail="Неавторизовано")
    try:
        payload = jwt.decode(access_token, SECRET_KEY, algorithms=[ALGORITHM])
        user_id = payload.get("user_id")
        role = payload.get("role")
        if user_id is None or role is None:
            raise HTTPException(status_code=401)
        return user_id, role
    except jwt.PyJWTError:
        raise HTTPException(status_code=401, detail="Недійсний токен")

def admin_required(user_data: tuple = Depends(get_current_user)) -> bool:
    user_id, role = user_data
    if role != "admin":
        raise HTTPException(status_code=403, detail="Доступ лише для адміністраторів")
    return True

def generate_code():
    alphabet = string.ascii_uppercase + string.digits
    return ''.join(secrets.choice(alphabet) for _ in range(6))


def admin_required(user_data: tuple = Depends(get_current_user)) -> bool:
    user_id, role = user_data
    if role != "admin":
        raise HTTPException(status_code=403, detail="Доступ лише для адміністраторів")
    return True


@app.get("/")
async def home(request: Request):
    return templates.TemplateResponse('index.html', {'request': request})

@app.get("/register")
async def create_user1(request: Request):
    return templates.TemplateResponse('register.html',{'request':request})

@app.post("/register")
async def create_user2(request: Request,username:str=Form(),
                        password:str=Form(),email:str=Form(),
                        session: AsyncSession = Depends(get_session)):
    new_user = User(username=username,email=email)
    new_user.set_password(password)
    session.add(new_user)
    await session.commit()
    await session.refresh(new_user)

    tg_code = generate_code()
    user_in_tg = Users_in_telegram(tg_code=tg_code,user_in_site=new_user.id)
    session.add(user_in_tg)
    await session.commit()

    return templates.TemplateResponse('register.html',{'request':request,'message':'Ви успішно зареєстровані!', "tg_message":f"Якщо ви хочете отримувати сповіщення про зміну статусу ваших заявок - переходьте до (посилання на бота)\\nТа надайте йому цей код: {tg_code}"})


@app.get("/login")
async def aut_user1(request: Request, error:str = None):
    return templates.TemplateResponse('login.html', {'request': request,'error':error})

@app.post("/login")
async def aut_user2(
    response: Response,
    form_data: OAuth2PasswordRequestForm = Depends(),
    session: AsyncSession = Depends(get_session)
):
    user_select = await session.execute( select(User).filter(User.username == form_data.username))
    user = user_select.scalars().first()

    if not user or not bcrypt.checkpw(form_data.password.encode(), user.password.encode()):
        return RedirectResponse(url="/login/?error=Пароль або логін невірний, спробуйте ще раз", status_code=302)

    token_data = {
        "user_id": user.id,
        "role": "admin" if user.is_admin else "user",
        "exp": datetime.utcnow() + timedelta(hours=1)
    }
    token = jwt.encode(token_data, SECRET_KEY, algorithm=ALGORITHM)

    redirect_url = "/admin_problems" if user.is_admin else "/my_all_problems"
    response = RedirectResponse(url=redirect_url, status_code=302)
    response.set_cookie(
        key="access_token",
        value=token,
        httponly=True,
        max_age=60*60*24*3,
        samesite="lax"
    )
    return response

@app.get("/add_problem")
async def get_add_problem(request: Request):
    return templates.TemplateResponse("add_problem.html", {"request": request})

@app.post("/add_problem")
async def post_add_problem(
    request: Request,
    title: str = Form(),
    description: str = Form(),
    desired_time: str = Form(None),
    img: UploadFile = File(None),
    current_user: tuple = Depends(get_current_user),
    session: AsyncSession = Depends(get_session)
):
    from datetime import datetime
    desired_resolution_time = None
    if desired_time:
        try:
            desired_resolution_time = datetime.fromisoformat(desired_time.replace('T', ' '))
        except ValueError:
            pass

    image_url = None
    if img and img.filename:
        import os
        os.makedirs("static/uploads", exist_ok=True)
        file_path = f"static/uploads/{img.filename}"
        with open(file_path, "wb") as buffer:
            buffer.write(await img.read())
        image_url = f"/uploads/{img.filename}"

    new_problem = Problem(
        title=title,
        description=description,
        desired_resolution_time=desired_resolution_time,
        image_url=image_url,
        user_id=current_user[0]
    )
    session.add(new_problem)
    await session.commit()
    await session.refresh(new_problem)

    return templates.TemplateResponse("add_problem.html", {"request": request, "message": "Заявка успішно створена!"})

async def init_db():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

@app.get("/service_complete")
async def get_service_complete(request: Request):
    return templates.TemplateResponse("service_complete.html", {"request": request})

@app.post('/service_complete')
async def service_complete(request: Request, work_done: str = Form(), parts_used: str = Form(), problem_id:int = Form(),current_user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session), is_admin: int = Depends(admin_required)):
    problem = await session.execute(select(Problem).filter_by(id=problem_id))
    problem = problem.scalars().one_or_none()
    warranty_info = f"# {problem_id}\\nТип послуги: сервісне обслуговування\\nДата початку робіт: {problem.date_created.date()}\\nДата завершення робіт: {datetime.date.today()}\\nГарантія розповсюджується на деталі що використовувалися в роботі, та механізми що були полагоджені\\nДата завершення гарантії: {datetime.date.today() + timedelta(days=180)}"
    new_service_record = ServiceRecord(work_done=work_done, parts_used=parts_used, problem_id=problem_id,warranty_info=warranty_info)
    session.add(new_service_record)
    await session.commit()
    problem.status = 'Завершено'
    session.add(problem)
    await session.commit()
    return templates.TemplateResponse('service_complete.html', {'request': request, "message": 'Запис додано!', "problem_id": problem.id})


@app.get('/new_problems')
async def user_problems(request: Request,session: AsyncSession = Depends(get_session) , is_admin: int = Depends(admin_required)):
    new_problems = await session.execute(select(Problem).filter_by(status="В обробці"))
    new_problems = new_problems.scalars().all()
    return templates.TemplateResponse('all_problems.html',{'request':request,'problems':new_problems})

@app.get('/all_problems_admin')
async def all_problems_admin(request: Request, session: AsyncSession = Depends(get_session), is_admin: int = Depends(admin_required)):
    all_problems = await session.execute(select(Problem))
    problems = all_problems.scalars().all()

    stats = {
        'processing': len([p for p in problems if p.status == 'В обробці']),
        'in_work': len([p for p in problems if p.status == 'У роботі']),
        'answered': len([p for p in problems if p.status == 'Є відповідь']),
        'completed': len([p for p in problems if p.status == 'Завершено'])
    }

    return templates.TemplateResponse('all_problems.html', {'request': request, 'problems': problems, 'stats': stats})


@app.get('/problem')
async def user_problem(problem_id: int, request: Request, session: AsyncSession = Depends(get_session), is_admin: int = Depends(admin_required)):
    problem = await session.execute(select(Problem).filter_by(id = problem_id))
    problem = problem.scalars().first()
    return templates.TemplateResponse('problem_check.html', {'request': request,'problem':problem})

@app.post('/problem')
async def take_problem(request: Request, current_user: User = Depends(get_current_user),id:int=Form(), session: AsyncSession = Depends(get_session), is_admin: int = Depends(admin_required)):
    problem = await session.execute(select(Problem).filter_by(id=id))
    problem = problem.scalar_one_or_none()
    if problem:
        problem.status = 'У роботі'
        problem.admin_id = current_user[0]
        session.add(problem)
        await session.commit()
        await session.refresh(problem)
    return templates.TemplateResponse('problem_check.html', {'request': request, 'problem': problem, 'message':'Заявку взято в роботу!'})

@app.get('/admin_problems')
async def admin_problams(request: Request, current_user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session),is_admin: int = Depends(admin_required)):
    new_problems = await session.execute(select(Problem).filter_by(admin_id = current_user[0]))
    new_problems = new_problems.scalars().all()
    return templates.TemplateResponse('admin_problems.html',{'request': request, 'problems': new_problems})

@app.get('/add_answer')
async def add_answer( problem_id: int,request: Request, is_admin: int = Depends(admin_required)):
    return templates.TemplateResponse('add_answer.html', {'request': request, 'id':problem_id})

@app.post('/add_answer')
async def add_answer(request: Request,problem_id:int = Form() , current_user: User = Depends(get_current_user), message:str= Form(),session: AsyncSession = Depends(get_session), is_admin: int = Depends(admin_required) ):
    new_answer = AdminResponse(message=message, admin_id = current_user[0], problem_id= problem_id)
    session.add(new_answer)
    await session.commit()

    problem = await session.execute(select(Problem).filter_by(id=problem_id))
    problem = problem.scalars().one_or_none()
    problem.status = 'Є відповідь'
    session.add(problem)
    await session.commit()
    return templates.TemplateResponse('add_answer.html', {'request': request, 'message':'Відповідь збережена!'})

@app.get('/my_all_problems')
async def my_all_prblms(request: Request, current_user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    all_problems = await session.execute(select(Problem).filter_by(user_id=current_user[0]))
    problems = all_problems.scalars().all()
    return templates.TemplateResponse('all_my_problems.html',{'request':request,'problems':problems})

@app.get('/check_message')
async def my_all_prblms(id :int, request: Request, current_user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    problem = await session.execute(select(Problem).filter_by(id=id))
    problem = problem.scalars().one_or_none()
    problem_answer = await session.execute(select(AdminResponse).filter_by(problem_id=id))
    problem_answer = problem_answer.scalars().one_or_none()

    # позначення відповіді як прочитаної
    if problem_answer and not problem_answer.is_read:
        problem_answer.is_read = True
        session.add(problem_answer)
        await session.commit()

    return templates.TemplateResponse('check_message.html',{'request':request, 'problem':problem, 'answer':problem_answer})

@app.post('/delete_problem')
async def delete_problem(
    request: Request,
    problem_id: int = Form(),
    session: AsyncSession = Depends(get_session),
    is_admin: int = Depends(admin_required)
):
    problem = await session.execute(select(Problem).filter_by(id=problem_id))
    problem = problem.scalars().one_or_none()

    if problem:
        await session.execute(select(AdminResponse).filter_by(problem_id=problem_id).delete())
        await session.execute(select(ServiceRecord).filter_by(problem_id=problem_id).delete())
        await session.delete(problem)
        await session.commit()
        return RedirectResponse(url="/all_problems_admin", status_code=302)

    return RedirectResponse(url="/all_problems_admin", status_code=302)

@app.get('/service_record_review')
async def service_record_review(id:int, request: Request, current_user: User = Depends(get_current_user), session: AsyncSession = Depends(get_session)):
    problem = await session.execute(select(Problem).filter_by(id=id))
    problem = problem.scalars().one_or_none()
    service_record = await session.execute(select(ServiceRecord).filter_by(problem_id = id))
    my_service_record = service_record.scalars().one_or_none()
    return templates.TemplateResponse('service_check.html',{'request':request, 'problem':problem, 'service_record':my_service_record})



@app.get("/logout")
async def logout(response: Response):
    response = RedirectResponse(url="/login", status_code=302)
    response.delete_cookie("access_token")
    return response

@app.on_event("startup")
async def on_startup():
    await init_db()
