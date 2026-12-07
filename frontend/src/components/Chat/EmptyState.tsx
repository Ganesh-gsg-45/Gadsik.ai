import React, { useRef, useState, useMemo } from 'react';
import {
  Sparkles,
  FileText,
  UploadCloud,
  Cpu,
  Search,
  Code2,
  BookOpen,
  ArrowUpRight,
  MessageSquare,
  Zap,
  BarChart3,
  Layers,
} from 'lucide-react';
import { useChat } from '../../context/ChatContext';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';
import './EmptyState.css';

interface EmptyStateProps {
  onSelectPrompt: (prompt: string) => void;
  onOpenDocDrawer?: () => void;
}

export const EmptyState: React.FC<EmptyStateProps> = ({ onSelectPrompt, onOpenDocDrawer }) => {
  const { uploadDocument, isUploading } = useChat();
  const { user } = useAuth();
  const toast = useToast();
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [isDragging, setIsDragging] = useState(false);

  // Time-aware greeting
  const greeting = useMemo(() => {
    const hour = new Date().getHours();
    if (hour < 12) return 'Good morning';
    if (hour < 18) return 'Good afternoon';
    return 'Good evening';
  }, []);

  const userName = user?.email ? user.email.split('@')[0] : 'there';

  const handleFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (file && file.type === 'application/pdf') {
      try {
        await uploadDocument(file);
        toast.success(`Uploaded ${file.name}. Vector indexing started!`);
      } catch {
        toast.error('Failed to upload document');
      }
    }
  };

  const handleDrop = async (e: React.DragEvent) => {
    e.preventDefault();
    setIsDragging(false);
    const file = e.dataTransfer.files?.[0];
    if (file && file.type === 'application/pdf') {
      try {
        await uploadDocument(file);
        toast.success(`Uploaded ${file.name}. Vector indexing started!`);
      } catch {
        toast.error('Failed to upload document');
      }
    }
  };

  // 6 Quick Action Shortcuts
  const quickActions = [
    {
      id: 'ask',
      icon: <MessageSquare size={16} />,
      label: 'Ask Anything',
      prompt: 'What are the most exciting breakthroughs in AI and robotics right now?',
    },
    {
      id: 'chat-pdf',
      icon: <FileText size={16} />,
      label: 'Chat with PDF',
      action: () => (onOpenDocDrawer ? onOpenDocDrawer() : fileInputRef.current?.click()),
    },
    {
      id: 'summarize',
      icon: <Layers size={16} />,
      label: 'Summarize Document',
      prompt: 'Please provide an executive summary and core takeaways for my active document.',
    },
    {
      id: 'explain',
      icon: <Zap size={16} />,
      label: 'Explain Concepts',
      prompt: 'Explain the internal architecture of Transformer models and attention mechanisms in simple terms.',
    },
    {
      id: 'code',
      icon: <Code2 size={16} />,
      label: 'Generate Code',
      prompt: 'Write a Python FastAPI service with ChromaDB vector search and JWT auth.',
    },
    {
      id: 'analyze',
      icon: <BarChart3 size={16} />,
      label: 'Analyze Documents',
      prompt: 'Extract key statistical data, findings, and methodologies from this research document.',
    },
  ];

  // 4 Featured Interactive Cards
  const samplePrompts = [
    {
      category: 'RAG Knowledge',
      icon: <Search size={16} />,
      title: 'How Vector Search & RAG Work',
      desc: 'Deep-dive into embeddings, chunking strategies, and ChromaDB cosine similarity.',
      prompt: 'Explain how Retrieval-Augmented Generation (RAG) works under the hood with embeddings, chunking, and ChromaDB vector search.',
    },
    {
      category: 'Research & Summary',
      icon: <BookOpen size={16} />,
      title: 'Structured Document Takeaways',
      desc: 'Extract main themes, citations, and critical conclusions from your PDF.',
      prompt: 'Summarize the main concepts and takeaways from the uploaded document, and list the key algorithms covered.',
    },
    {
      category: 'Machine Learning',
      icon: <Cpu size={16} />,
      title: 'Compare Machine Learning Models',
      desc: 'Evaluate Supervised, Unsupervised, and RL approaches with trade-off analysis.',
      prompt: 'Compare Supervised vs Unsupervised learning models in detail. What are the key trade-offs and real-world use cases?',
    },
    {
      category: 'Software Engineering',
      icon: <Code2 size={16} />,
      title: 'Async Architecture & Backend Design',
      desc: 'Architect a production-grade async service with background job queues.',
      prompt: 'Write a Python FastAPI async endpoint that handles background document processing and stores metadata in PostgreSQL.',
    },
  ];

  return (
    <div className="empty-state-container">
      {/* Brand Header & Greeting */}
      <div className="empty-hero-header">
        <div className="empty-brand-badge">
          <Sparkles size={13} />
          <span>RAG Based Chatbot 3.0 Workspace</span>
        </div>

        <h1 className="empty-title">
          {greeting}, <span className="user-highlight">{userName}</span>
        </h1>
        <p className="empty-subtitle">
          Your intelligent AI workspace for document-grounded research, semantic vector retrieval, and advanced reasoning.
        </p>
      </div>

      {/* PDF Dropzone Banner */}
      <input
        ref={fileInputRef}
        type="file"
        accept="application/pdf"
        style={{ display: 'none' }}
        onChange={handleFileChange}
      />
      <div
        className={`pdf-dropzone-hero ${isDragging ? 'dragging' : ''}`}
        onClick={() => fileInputRef.current?.click()}
        onDragOver={(e) => { e.preventDefault(); setIsDragging(true); }}
        onDragLeave={() => setIsDragging(false)}
        onDrop={handleDrop}
        role="button"
        tabIndex={0}
      >
        <div className="dropzone-left">
          <div className="dropzone-icon">
            <UploadCloud size={20} />
          </div>
          <div className="dropzone-text-group">
            <div className="dropzone-primary-text">
              {isUploading ? 'Uploading and indexing PDF vector chunks...' : 'Drop a PDF here to begin grounded RAG chat'}
            </div>
            <div className="dropzone-sub-text">
              Supports up to 25MB • Automatic semantic chunking & page-level citation verification
            </div>
          </div>
        </div>
        <button
          type="button"
          className="dropzone-btn"
          disabled={isUploading}
          onClick={(e) => {
            e.stopPropagation();
            fileInputRef.current?.click();
          }}
        >
          {isUploading ? 'Indexing...' : 'Browse PDF'}
        </button>
      </div>

      {/* 6 Quick Action Shortcuts */}
      <div className="quick-actions-bar">
        {quickActions.map((action) => (
          <button
            key={action.id}
            className="quick-action-pill"
            onClick={() => {
              if (action.action) {
                action.action();
              } else if (action.prompt) {
                onSelectPrompt(action.prompt);
              }
            }}
          >
            <span className="quick-action-icon">{action.icon}</span>
            <span className="quick-action-label">{action.label}</span>
          </button>
        ))}
      </div>

      {/* Suggested Prompt Cards */}
      <div className="prompt-cards-grid">
        {samplePrompts.map((item, idx) => (
          <div
            key={idx}
            className="prompt-card"
            onClick={() => onSelectPrompt(item.prompt)}
          >
            <div className="prompt-card-top">
              <span className="card-category-pill">{item.category}</span>
              <span className="card-arrow-icon">
                <ArrowUpRight size={14} />
              </span>
            </div>

            <div className="prompt-card-title-row">
              <span className="prompt-card-icon">{item.icon}</span>
              <h3 className="prompt-card-title">{item.title}</h3>
            </div>

            <p className="prompt-card-desc">{item.desc}</p>
          </div>
        ))}
      </div>
    </div>
  );
};
