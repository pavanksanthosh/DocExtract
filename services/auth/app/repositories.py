"""Database repositories for auth service."""
from typing import Optional
from sqlalchemy.orm import Session
from datetime import datetime

from shared.database.models import User, APIToken


class UserRepository:
    """Repository for user database operations."""
    
    @staticmethod
    def get_user_by_email(db: Session, email: str) -> Optional[User]:
        """Get user by email."""
        return db.query(User).filter(User.email == email).first()
    
    @staticmethod
    def get_user_by_id(db: Session, user_id: int) -> Optional[User]:
        """Get user by ID."""
        return db.query(User).filter(User.id == user_id).first()
    
    @staticmethod
    def get_user_count(db: Session) -> int:
        """Get total number of users."""
        return db.query(User).count()

    @staticmethod
    def create_user(db: Session, email: str, password_hash: str, role: str = "user") -> User:
        """Create new user."""
        user = User(
            email=email,
            password_hash=password_hash,
            role=role
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        return user


class APITokenRepository:
    """Repository for API token database operations."""
    
    @staticmethod
    def create_token(
        db: Session,
        user_id: int,
        token_hash: str,
        name: str,
        expires_at: Optional[datetime] = None
    ) -> APIToken:
        """Create new API token."""
        token = APIToken(
            user_id=user_id,
            token_hash=token_hash,
            name=name,
            expires_at=expires_at
        )
        db.add(token)
        db.commit()
        db.refresh(token)
        return token
    
    @staticmethod
    def get_user_tokens(db: Session, user_id: int) -> list[APIToken]:
        """Get all tokens for a user."""
        return db.query(APIToken).filter(APIToken.user_id == user_id).all()
    
    @staticmethod
    def get_token_by_id(db: Session, token_id: int) -> Optional[APIToken]:
        """Get token by ID."""
        return db.query(APIToken).filter(APIToken.id == token_id).first()
    
    @staticmethod
    def delete_token(db: Session, token_id: int) -> bool:
        """Delete token by ID."""
        token = db.query(APIToken).filter(APIToken.id == token_id).first()
        if token:
            db.delete(token)
            db.commit()
            return True
        return False
    
    @staticmethod
    def update_last_used(db: Session, token_id: int):
        """Update token last used timestamp."""
        token = db.query(APIToken).filter(APIToken.id == token_id).first()
        if token:
            token.last_used_at = datetime.utcnow()
            db.commit()
