"""Database repositories for config service."""
import structlog
from sqlalchemy.orm import Session
from typing import Optional, List, Dict, Any

from shared.database.models import SystemConfig

logger = structlog.get_logger()


class ConfigRepository:
    """Repository for system configuration operations."""
    
    @staticmethod
    def get_config_by_key(db: Session, key: str) -> Optional[SystemConfig]:
        """
        Get configuration by key.
        
        Args:
            db: Database session
            key: Configuration key
            
        Returns:
            SystemConfig if found, None otherwise
        """
        return db.query(SystemConfig).filter(SystemConfig.key == key).first()
    
    @staticmethod
    def get_all_config(db: Session) -> List[SystemConfig]:
        """
        Get all configuration entries.
        
        Args:
            db: Database session
            
        Returns:
            List of SystemConfig
        """
        return db.query(SystemConfig).all()
    
    @staticmethod
    def upsert_config(
        db: Session,
        key: str,
        value_encrypted: str,
        updated_by: int
    ) -> SystemConfig:
        """
        Insert or update configuration.
        
        Args:
            db: Database session
            key: Configuration key
            value_encrypted: Encrypted value
            updated_by: User ID who updated
            
        Returns:
            SystemConfig
        """
        config = ConfigRepository.get_config_by_key(db, key)
        
        if config:
            config.value_encrypted = value_encrypted
            config.updated_by = updated_by
        else:
            config = SystemConfig(
                key=key,
                value_encrypted=value_encrypted,
                updated_by=updated_by
            )
            db.add(config)
        
        db.commit()
        db.refresh(config)
        
        logger.info("config_updated", key=key, updated_by=updated_by)
        
        return config
    
    @staticmethod
    def delete_config(db: Session, key: str):
        """
        Delete configuration by key.
        
        Args:
            db: Database session
            key: Configuration key
        """
        config = ConfigRepository.get_config_by_key(db, key)
        if config:
            db.delete(config)
            db.commit()
            logger.info("config_deleted", key=key)
