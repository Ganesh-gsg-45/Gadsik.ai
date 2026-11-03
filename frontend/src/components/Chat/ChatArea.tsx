import React, { useRef, useEffect, useState, useCallback } from 'react';
import {
  PanelLeftOpen,
  Sparkles,
  Layers,
  ArrowDown,
  SlidersHorizontal,
} from 'lucide-react';
import { useChat } from '../../context/ChatContext';
import { EmptyState } from './EmptyState';
import { MessageItem, ThinkingMessage } from './MessageItem';
import { InputBox } from './InputBox';
import type { CitationRef } from '../../types';
import './ChatArea.css';

interface ChatAreaProps {
  isSidebarOpen: boolean;
  onToggleSidebar: () => void;
  onOpenDocDrawer: () => void;
  isInspectorOpen: boolean;
  onToggleInspector: () => void;
  onCitationClick: (citation: CitationRef) => void;
}

export const ChatArea: React.FC<ChatAreaProps> = ({
  isSidebarOpen,
  onToggleSidebar,
  onOpenDocDrawer,
  isInspectorOpen,
  onToggleInspector,
  onCitationClick,
}) => {
  const {
    messages,
    currentConversation,
    documents,
    isGenerating,
    sendMessage,
    newChat,
  } = useChat();

  const [promptText, setPromptText] = useState<string>('');
  const [showScrollBottom, setShowScrollBottom] = useState(false);
  const scrollRef = useRef<HTMLDivElement>(null);

  // Auto-scroll on new message
  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [messages, isGenerating]);

  // Handle scroll detection for scroll-to-bottom button
  const handleScroll = useCallback(() => {
    if (!scrollRef.current) return;
    const { scrollTop, scrollHeight, clientHeight } = scrollRef.current;
    const isUp = scrollHeight - scrollTop - clientHeight > 180;
    setShowScrollBottom(isUp);
  }, []);

  const scrollToBottom = () => {
    if (scrollRef.current) {
      scrollRef.current.scrollTo({
        top: scrollRef.current.scrollHeight,
        behavior: 'smooth',
      });
    }
  };

  const handleSelectPrompt = (prompt: string) => {
    setPromptText(prompt);
  };

  const handleSend = async (text: string) => {
    setPromptText('');
    await sendMessage(text);
  };

  return (
    <main className="chat-area-container">
      {/* Top Header */}
      <header className="chat-header">
        <div className="chat-header-left">
          {!isSidebarOpen && (
            <button
              className="sidebar-toggle-btn"
              onClick={onToggleSidebar}
              title="Open sidebar"
              aria-label="Open sidebar"
            >
              <PanelLeftOpen size={18} />
            </button>
          )}

          <div className="header-title-pill">
            <span className="conv-title-text">{currentConversation?.title || 'New Chat'}</span>
            <span className="model-pill-badge">Gemini Flash RAG</span>
          </div>
        </div>

        <div className="chat-header-right">
          {/* Document Knowledge Base Trigger */}
          {documents.length > 0 && (
            <button
              className="header-action-btn"
              onClick={onOpenDocDrawer}
              title="View attached documents & RAG status"
            >
              <Layers size={14} color="var(--accent-primary)" />
              <span className="hide-on-mobile">Docs</span>
              <span className="doc-count-badge">{documents.length}</span>
            </button>
          )}

          {/* Source Inspector Toggle */}
          <button
            className={`header-action-btn ${isInspectorOpen ? 'active' : ''}`}
            onClick={onToggleInspector}
            title={isInspectorOpen ? 'Hide source inspector' : 'Show citations & source inspector'}
          >
            <SlidersHorizontal size={14} color={isInspectorOpen ? 'var(--accent-primary)' : 'currentColor'} />
            <span className="hide-on-mobile">Inspector</span>
          </button>

          {/* New Chat Button */}
          {messages.length > 0 && (
            <button
              className="header-action-btn"
              onClick={newChat}
              title="Start a new chat session"
            >
              <Sparkles size={14} />
              <span className="hide-on-mobile">New</span>
            </button>
          )}
        </div>
      </header>

      {/* Messages Scroll Area */}
      <div className="messages-scroll-view" ref={scrollRef} onScroll={handleScroll}>
        {messages.length === 0 ? (
          <EmptyState
            onSelectPrompt={handleSelectPrompt}
            onOpenDocDrawer={onOpenDocDrawer}
          />
        ) : (
          <div className="messages-list-wrapper">
            {messages.map((msg) => (
              <MessageItem
                key={msg.id}
                message={msg}
                onCitationClick={onCitationClick}
                onSelectFollowUp={handleSend}
              />
            ))}

            {isGenerating && <ThinkingMessage />}
          </div>
        )}
      </div>

      {/* Floating Scroll to Bottom Button */}
      {showScrollBottom && (
        <button
          className="scroll-to-bottom-btn"
          onClick={scrollToBottom}
          title="Scroll to latest message"
          aria-label="Scroll to bottom"
        >
          <ArrowDown size={16} />
        </button>
      )}

      {/* Floating Capsule Input Box */}
      <InputBox
        initialValue={promptText}
        onSend={handleSend}
        onOpenDocDrawer={onOpenDocDrawer}
      />
    </main>
  );
};
