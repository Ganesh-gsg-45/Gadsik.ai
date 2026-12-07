import React, { useState } from 'react';
import {
  MessageSquare,
  Plus,
  Search,
  Trash2,
  Edit2,
  Check,
  X,
  Sun,
  Moon,
  Settings,
  PanelLeftClose,
  FileText,
  Sparkles,
  Layers
} from 'lucide-react';
import { useChat } from '../../context/ChatContext';
import { useAuth } from '../../context/AuthContext';
import { useToast } from '../../context/ToastContext';
import './Sidebar.css';

interface SidebarProps {
  isOpen: boolean;
  onToggle: () => void;
  onOpenSettings: () => void;
  onOpenDocDrawer?: () => void;
  theme: 'dark' | 'light';
  onToggleTheme: () => void;
}

export const Sidebar: React.FC<SidebarProps> = ({
  isOpen,
  onToggle,
  onOpenSettings,
  onOpenDocDrawer,
  theme,
  onToggleTheme,
}) => {
  const {
    conversations,
    currentConversationId,
    selectConversation,
    newChat,
    renameConversation,
    deleteConversation,
    searchQuery,
    setSearchQuery,
    backendHealthy,
    documents,
  } = useChat();
  const { user } = useAuth();
  const toast = useToast();

  const [editingId, setEditingId] = useState<string | null>(null);
  const [editTitle, setEditTitle] = useState<string>('');

  const handleStartRename = (e: React.MouseEvent, id: string, currentTitle: string | null) => {
    e.stopPropagation();
    setEditingId(id);
    setEditTitle(currentTitle || 'New Chat');
  };

  const handleSaveRename = async (e: React.MouseEvent | React.FormEvent, id: string) => {
    e.stopPropagation();
    if (editTitle.trim()) {
      try {
        await renameConversation(id, editTitle.trim());
        toast.success('Conversation renamed');
      } catch {
        toast.error('Failed to rename conversation');
      }
    }
    setEditingId(null);
  };

  const handleCancelRename = (e: React.MouseEvent) => {
    e.stopPropagation();
    setEditingId(null);
  };

  const handleDelete = async (e: React.MouseEvent, id: string) => {
    e.stopPropagation();
    if (window.confirm('Delete this conversation? All associated messages and vectors will be removed.')) {
      try {
        await deleteConversation(id);
        toast.info('Conversation deleted');
      } catch {
        toast.error('Failed to delete conversation');
      }
    }
  };

  // Filter conversations
  const filteredConversations = conversations.filter((c) =>
    (c.title || 'New Chat').toLowerCase().includes(searchQuery.toLowerCase())
  );

  // Group by relative time (Today, Yesterday, Previous 7 Days, Older)
  const groupConversations = () => {
    const today: typeof conversations = [];
    const yesterday: typeof conversations = [];
    const last7Days: typeof conversations = [];
    const older: typeof conversations = [];

    const now = new Date();
    const todayStart = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
    const yesterdayStart = todayStart - 86400000;
    const sevenDaysStart = todayStart - 7 * 86400000;

    filteredConversations.forEach((conv) => {
      const convTime = new Date(conv.updated_at || conv.created_at).getTime();
      if (convTime >= todayStart) {
        today.push(conv);
      } else if (convTime >= yesterdayStart) {
        yesterday.push(conv);
      } else if (convTime >= sevenDaysStart) {
        last7Days.push(conv);
      } else {
        older.push(conv);
      }
    });

    return { today, yesterday, last7Days, older };
  };

  const { today, yesterday, last7Days, older } = groupConversations();

  const renderGroup = (title: string, list: typeof conversations) => {
    if (list.length === 0) return null;

    return (
      <div className="conv-group" key={title}>
        <div className="section-label">{title}</div>
        {list.map((conv) => {
          const isActive = conv.id === currentConversationId;
          const isEditing = conv.id === editingId;
          const hasDocPrefix = (conv.title || '').startsWith('Doc: ');

          return (
            <div
              key={conv.id}
              className={`conversation-item ${isActive ? 'active' : ''}`}
              onClick={() => selectConversation(conv.id)}
            >
              <div className="conv-title-wrapper">
                {hasDocPrefix ? (
                  <FileText size={14} className="conv-type-icon doc" />
                ) : (
                  <MessageSquare size={14} className="conv-type-icon chat" />
                )}

                {isEditing ? (
                  <input
                    type="text"
                    className="rename-input"
                    value={editTitle}
                    onChange={(e) => setEditTitle(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter') handleSaveRename(e, conv.id);
                      if (e.key === 'Escape') setEditingId(null);
                    }}
                    autoFocus
                    onClick={(e) => e.stopPropagation()}
                  />
                ) : (
                  <span className="conv-title">{conv.title || 'New Chat'}</span>
                )}
              </div>

              <div className="conv-actions">
                {isEditing ? (
                  <>
                    <button
                      className="conv-action-btn save"
                      onClick={(e) => handleSaveRename(e, conv.id)}
                      title="Save"
                    >
                      <Check size={13} />
                    </button>
                    <button
                      className="conv-action-btn cancel"
                      onClick={handleCancelRename}
                      title="Cancel"
                    >
                      <X size={13} />
                    </button>
                  </>
                ) : (
                  <>
                    <button
                      className="conv-action-btn"
                      onClick={(e) => handleStartRename(e, conv.id, conv.title)}
                      title="Rename"
                    >
                      <Edit2 size={12} />
                    </button>
                    <button
                      className="conv-action-btn delete"
                      onClick={(e) => handleDelete(e, conv.id)}
                      title="Delete"
                    >
                      <Trash2 size={12} />
                    </button>
                  </>
                )}
              </div>
            </div>
          );
        })}
      </div>
    );
  };

  return (
    <aside className={`sidebar-container ${!isOpen ? 'sidebar-collapsed' : ''}`}>
      {/* Brand Header */}
      <div className="sidebar-header">
        <div className="brand-logo">
          <div className="brand-icon">
            <Sparkles size={16} />
          </div>
          <span className="brand-name">RAG Based Chatbot</span>
          <span className="brand-badge">3.0 PRO</span>
        </div>

        <button
          className="sidebar-toggle-btn"
          onClick={onToggle}
          title="Close sidebar"
          aria-label="Close sidebar"
        >
          <PanelLeftClose size={18} />
        </button>
      </div>

      {/* New Chat Primary Action */}
      <div className="sidebar-actions">
        <button className="new-chat-btn" onClick={newChat}>
          <div className="new-chat-btn-left">
            <Plus size={15} />
            <span>New Chat</span>
          </div>
          <span className="shortcut-pill">Ctrl+K</span>
        </button>
      </div>

      {/* Quick Access: Document Knowledge Base */}
      {onOpenDocDrawer && (
        <div className="sidebar-secondary-action">
          <button className="doc-library-btn" onClick={onOpenDocDrawer}>
            <div className="doc-library-left">
              <Layers size={14} color="var(--accent-primary)" />
              <span>Knowledge Base</span>
            </div>
            {documents.length > 0 && (
              <span className="doc-badge-count">{documents.length}</span>
            )}
          </button>
        </div>
      )}

      {/* Search Input */}
      <div className="sidebar-search">
        <Search size={13} className="search-icon" />
        <input
          type="text"
          className="search-input"
          placeholder="Search chats..."
          value={searchQuery}
          onChange={(e) => setSearchQuery(e.target.value)}
        />
        {searchQuery && (
          <button className="clear-search-btn" onClick={() => setSearchQuery('')}>
            <X size={12} />
          </button>
        )}
      </div>

      {/* Chat History Grouped */}
      <div className="conversations-list">
        {filteredConversations.length === 0 ? (
          <div className="empty-history-text">
            {searchQuery ? 'No matching conversations' : 'No chats yet'}
          </div>
        ) : (
          <>
            {renderGroup('Today', today)}
            {renderGroup('Yesterday', yesterday)}
            {renderGroup('Previous 7 Days', last7Days)}
            {renderGroup('Older', older)}
          </>
        )}
      </div>

      {/* User Profile & Settings Footer */}
      <div className="sidebar-footer">
        <div className="backend-health-indicator" title={backendHealthy ? "Connected to FastAPI & Supabase" : "Backend API offline"}>
          <span className={`health-dot ${backendHealthy ? 'online' : 'offline'}`} />
          <span className="health-label">{backendHealthy ? 'API Connected' : 'Connecting API...'}</span>
        </div>

        <div className="user-profile-row">
          <div className="user-profile-info" onClick={onOpenSettings} style={{ cursor: 'pointer' }}>
            <div className="user-avatar-small">
              {user?.email ? user.email.charAt(0).toUpperCase() : 'G'}
            </div>
            <div className="user-details-text">
              <span className="user-display-email" title={user?.email || 'Guest User'}>
                {user?.email ? user.email.split('@')[0] : 'Guest User'}
              </span>
              <span className="user-plan-label">Free Workspace</span>
            </div>
          </div>

          <div className="user-footer-actions">
            <button
              className="icon-action-btn"
              onClick={onToggleTheme}
              title={`Switch to ${theme === 'dark' ? 'Light' : 'Dark'} mode`}
            >
              {theme === 'dark' ? <Sun size={15} /> : <Moon size={15} />}
            </button>

            <button
              className="icon-action-btn"
              onClick={onOpenSettings}
              title="Settings"
            >
              <Settings size={15} />
            </button>
          </div>
        </div>
      </div>
    </aside>
  );
};
