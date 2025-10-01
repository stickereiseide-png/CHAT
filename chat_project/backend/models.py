from database import db
from datetime import datetime

class Atendente(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(100), nullable=False, unique=True)
    senha = db.Column(db.String(100), nullable=False)
    status = db.Column(db.String(20), nullable=False, default='offline')

class Cliente(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(100), nullable=False)
    session_id = db.Column(db.String(120), unique=True, nullable=False)

class ChatSessao(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    cliente_id = db.Column(db.Integer, db.ForeignKey('cliente.id'), nullable=False)
    atendente_id = db.Column(db.Integer, db.ForeignKey('atendente.id'), nullable=True)
    status = db.Column(db.String(20), nullable=False, default='aguardando') # aguardando, ativo_ia, ativo_humano, encerrado
    inicio = db.Column(db.DateTime, default=datetime.utcnow)
    
    cliente = db.relationship('Cliente', backref='sessoes')
    atendente = db.relationship('Atendente', backref='sessoes')

class Mensagem(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    sessao_id = db.Column(db.Integer, db.ForeignKey('chat_sessao.id'), nullable=False)
    remetente_tipo = db.Column(db.String(20), nullable=False)
    remetente_nome = db.Column(db.String(100), nullable=False)
    texto = db.Column(db.Text, nullable=False)
    timestamp = db.Column(db.DateTime, default=datetime.utcnow)
    lida = db.Column(db.Boolean, default=False, nullable=False) # Campo para confirmação de leitura
    
    sessao = db.relationship('ChatSessao', backref='mensagens')

class Faq(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    palavras_chave = db.Column(db.String(255), nullable=False)
    resposta = db.Column(db.Text, nullable=False)
