from datetime import datetime, timezone
from werkzeug.security import generate_password_hash, check_password_hash
from backend.extensions import db
from backend.services import token_cipher

class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    github_id = db.Column(db.String(100), unique=True, nullable=True)
    username = db.Column(db.String(100), unique=True, nullable=False)
    name = db.Column(db.String(100))
    email = db.Column(db.String(120), unique=True)
    avatar_url = db.Column(db.String(255))
    password_hash = db.Column(db.String(255))
    is_trial = db.Column(db.Boolean, default=False)
    access_token_encrypted = db.Column('access_token', db.String(500))

    @property
    def access_token(self):
        return token_cipher.decrypt(self.access_token_encrypted)

    @access_token.setter
    def access_token(self, value):
        self.access_token_encrypted = token_cipher.encrypt(value)
    created_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    
    def set_password(self, password):
        self.password_hash = generate_password_hash(password)
        
    def check_password(self, password):
        return check_password_hash(self.password_hash, password)
    
    repositories = db.relationship('Repository', backref='owner', lazy=True)
    settings = db.relationship('Settings', backref='user', uselist=False, lazy=True)

class Repository(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    # One row per user: two users may monitor the same repository.
    github_repo_id = db.Column(db.String(100), nullable=False)
    name = db.Column(db.String(100), nullable=False)
    full_name = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text)
    language = db.Column(db.String(50))
    is_private = db.Column(db.Boolean, default=False)
    is_monitored = db.Column(db.Boolean, default=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)

    __table_args__ = (
        db.UniqueConstraint('user_id', 'github_repo_id', name='uq_repository_user_github_id'),
    )

class IssueAnalysis(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    # The cache belongs to one user, so one user's analysis never answers another user's request.
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    issue_number = db.Column(db.Integer, nullable=False)
    repo_full_name = db.Column(db.String(200), nullable=False)
    summary = db.Column(db.Text)
    label = db.Column(db.String(50))
    priority = db.Column(db.String(20))
    suggested_action = db.Column(db.Text)
    ai_score = db.Column(db.Integer)
    created_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

    __table_args__ = (
        db.UniqueConstraint('user_id', 'repo_full_name', 'issue_number', name='uq_issue_analysis_user_issue'),
    )

class ActivityLog(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    action_type = db.Column(db.String(50), nullable=False)
    issue_number = db.Column(db.String(20))
    repo_name = db.Column(db.String(100))
    details = db.Column(db.Text)
    timestamp = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)

class Settings(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    auto_mode = db.Column(db.Boolean, default=False)
    agent_personality = db.Column(db.String(50), default='generalist')
    rules_json = db.Column(db.Text)
    notification_prefs = db.Column(db.Text)

class ChatMessage(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    role = db.Column(db.String(20), nullable=False)
    content = db.Column(db.Text, nullable=False)
    timestamp = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

class SecurityCase(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    finding_id = db.Column(db.String(300), nullable=False)
    source = db.Column(db.String(40), nullable=False)
    repository = db.Column(db.String(200), nullable=False)
    alert_number = db.Column(db.Integer, nullable=False)
    title = db.Column(db.String(500), nullable=False)
    severity = db.Column(db.String(30), nullable=False, default='unknown')
    status = db.Column(db.String(30), nullable=False, default='new')
    evidence_url = db.Column(db.String(500))
    linked_work_item_number = db.Column(db.Integer)
    linked_work_item_title = db.Column(db.String(500))
    linked_work_item_url = db.Column(db.String(500))
    linked_work_item_kind = db.Column(db.String(20))
    created_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    updated_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)

    __table_args__ = (
        db.UniqueConstraint('user_id', 'finding_id', name='uq_security_case_user_finding'),
    )

class AuthEvent(db.Model):
    """One row per sign-in event, so password guessing shows up in the logs."""
    id = db.Column(db.Integer, primary_key=True)
    event = db.Column(db.String(30), nullable=False)
    email = db.Column(db.String(120))
    ip_address = db.Column(db.String(45))
    created_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'))

class AppSession(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    token_hash = db.Column(db.String(64), unique=True, nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False, index=True)
    created_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc), nullable=False)
    expires_at = db.Column(db.DateTime(timezone=True), nullable=False)
    revoked_at = db.Column(db.DateTime(timezone=True))
