import asyncio
from models import User, async_session, engine, Base
from sqlalchemy.future import select

async def create_accounts():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with async_session() as session:
        admin = User(username="admin", email="admin@service.com", is_admin=True)
        admin.set_password("admin123")
        session.add(admin)

        clients = [
            User(username="client1", email="client1@example.com"),
            User(username="client2", email="client2@example.com"),
            User(username="client3", email="client3@example.com"),
            User(username="client4", email="client4@example.com"),
            User(username="client5", email="client5@example.com"),
        ]

        for client in clients:
            client.set_password("password123")
            session.add(client)

        await session.commit()

if __name__ == "__main__":
    asyncio.run(create_accounts())