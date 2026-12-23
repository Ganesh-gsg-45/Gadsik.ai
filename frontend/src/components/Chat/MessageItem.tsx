import React, { useState, useMemo } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import {
  Sparkles,
  Copy,
  Check,
  RotateCcw,
  Zap,
  Volume2,
  VolumeX,
  Bookmark,
  ArrowRight,
} from 'lucide-react';
import type { Message, CitationRef } from '../../types';
import { useAuth } from '../../context/AuthContext';
import { useVoice } from '../../context/VoiceContext';
import { useToast } from '../../context/ToastContext';
import './MessageItem.css';
import '../../styles/markdown.css';

interface MessageItemProps {
  message: Message;
  onRegenerate?: () => void;
  onCitationClick?: (citation: CitationRef) => void;
  onSelectFollowUp?: (text: string) => void;
}

export const MessageItem: React.FC<MessageItemProps> = ({
  message,
  onRegenerate,
  onCitationClick,
  onSelectFollowUp,
}) => {
  const { user } = useAuth();
  const toast = useToast();
  const [copied, setCopied] = useState(false);
  const isAssistant = message.role === 'assistant';

  const {
    isSpeaking,
    speakingMessageId,
    isTtsSupported,
    toggleSpeaking,
  } = useVoice();

  const isSpeakingThis = isSpeaking && speakingMessageId === message.id;

  const handleCopy = () => {
    navigator.clipboard.writeText(message.content);
    setCopied(true);
    toast.success('Copied response to clipboard');
    setTimeout(() => setCopied(false), 2000);
  };

  // Formatted timestamp
  const formattedTime = useMemo(() => {
    if (!message.created_at) return '';
    try {
      const date = new Date(message.created_at);
      return date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
    } catch {
      return '';
    }
  }, [message.created_at]);

  // Contextual Follow-up Chips for Assistant
  const followUpSuggestions = useMemo(() => {
    if (!isAssistant || message.content.length < 120 || message.content.startsWith('⚠️')) {
      return [];
    }
    return [
      'Can you summarize this into 3 key takeaways?',
      'Give a real-world code or practical example of this.',
      'What are the key trade-offs and edge cases?',
    ];
  }, [isAssistant, message.content]);

  // Transform citations in text into clickable interactive components
  const renderFormattedMarkdown = (content: string) => {
    return (
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        urlTransform={(url) =>
          url.startsWith('http://') || url.startsWith('https://') || url.startsWith('mailto:')
            ? url
            : ''
        }
        components={{
          code({ className, children, ...props }) {
            const match = /language-(\w+)/.exec(className || '');
            const language = match ? match[1] : '';
            const codeString = String(children).replace(/\n$/, '');

            if (className?.includes('language-') || codeString.includes('\n')) {
              return <CodeBlock language={language || 'code'} code={codeString} />;
            }
            return (
              <code className={className} {...props}>
                {children}
              </code>
            );
          },
          p({ children }) {
            // Check for citation patterns like [Page X] or (Source: Page X)
            return <p>{children}</p>;
          },
          // Custom render for links or citations
          a({ href, children }) {
            return (
              <a href={href} target="_blank" rel="noopener noreferrer">
                {children}
              </a>
            );
          },
        }}
      >
        {content}
      </ReactMarkdown>
    );
  };

  // Check if message has retrieved citations from tool_results
  const retrievedSources = message.tool_results?.retrieved_chunks || [];

  return (
    <article className={`message-row ${message.role}`}>
      {/* Avatar */}
      <div className={`message-avatar ${message.role}`}>
        {isAssistant ? (
          <Sparkles size={16} />
        ) : (
          <span>{user?.email ? user.email.charAt(0).toUpperCase() : 'U'}</span>
        )}
      </div>

      {/* Message Body */}
      <div className="message-body">
        {/* Author & Timestamp Header */}
        <div className="message-meta-header">
          <span className="author-name">
            {isAssistant ? 'RAG Based Chatbot' : user?.email ? user.email.split('@')[0] : 'You'}
          </span>
          {formattedTime && <span className="message-timestamp">{formattedTime}</span>}
        </div>

        {isAssistant ? (
          <div className="assistant-content-wrapper">
            {/* Markdown Body */}
            <div className="markdown-content">
              {renderFormattedMarkdown(message.content)}
            </div>

            {/* Citations Footer Row if RAG sources exist */}
            {retrievedSources.length > 0 && onCitationClick && (
              <div className="message-sources-banner">
                <span className="sources-label">
                  <Bookmark size={12} color="var(--citation-text)" />
                  Grounded Sources:
                </span>
                <div className="citation-pills-row">
                  {retrievedSources.map((chunk, idx) => (
                    <button
                      key={chunk.chunk_id || idx}
                      className="citation-pill-btn"
                      onClick={() =>
                        onCitationClick({
                          pageNumber: chunk.page_number,
                          snippet: chunk.text.slice(0, 180),
                          score: chunk.score,
                          documentName: chunk.document_name,
                        })
                      }
                      title={`Inspect ${chunk.document_name ? `${chunk.document_name}, ` : ''}Page ${chunk.page_number} source passage`}
                    >
                      <span>
                        {chunk.document_name ? `${chunk.document_name} · ` : ''}Page {chunk.page_number}
                      </span>
                      {chunk.score && (
                        <span className="pill-score">{Math.round(chunk.score * 100)}%</span>
                      )}
                    </button>
                  ))}
                </div>
              </div>
            )}

            {/* Action Bar */}
            <div className="message-actions-bar">
              <button className="msg-action-btn" onClick={handleCopy} title="Copy response">
                {copied ? <Check size={13} color="#10b981" /> : <Copy size={13} />}
                <span>{copied ? 'Copied' : 'Copy'}</span>
              </button>

              {/* Voice Read-Aloud */}
              {isTtsSupported && (
                <button
                  className={`msg-action-btn voice-speak-btn ${isSpeakingThis ? 'speaking-active' : ''}`}
                  onClick={() => toggleSpeaking(message.content, message.id)}
                  title={isSpeakingThis ? 'Stop speaking' : 'Listen to response aloud'}
                >
                  {isSpeakingThis ? (
                    <VolumeX size={13} color="#ef4444" />
                  ) : (
                    <Volume2 size={13} color="var(--accent-primary)" />
                  )}
                  <span>{isSpeakingThis ? 'Stop' : 'Listen'}</span>
                </button>
              )}

              {onRegenerate && (
                <button className="msg-action-btn" onClick={onRegenerate} title="Regenerate this response">
                  <RotateCcw size={13} />
                  <span>Regenerate</span>
                </button>
              )}

              {/* Token Counter */}
              {message.tokens_used ? (
                <div className="token-badge" title="Tokens consumed for this inference">
                  <Zap size={11} color="#f59e0b" />
                  <span>{message.tokens_used} tokens</span>
                </div>
              ) : null}
            </div>

            {/* Follow-up Question Chips */}
            {followUpSuggestions.length > 0 && onSelectFollowUp && (
              <div className="follow-up-suggestions-row">
                <span className="follow-up-hint">Suggested follow-ups:</span>
                <div className="follow-up-chips">
                  {followUpSuggestions.map((prompt, idx) => (
                    <button
                      key={idx}
                      className="follow-up-chip-btn"
                      onClick={() => onSelectFollowUp(prompt)}
                    >
                      <span>{prompt}</span>
                      <ArrowRight size={11} className="chip-arrow" />
                    </button>
                  ))}
                </div>
              </div>
            )}
          </div>
        ) : (
          <div className="user-bubble">{message.content}</div>
        )}
      </div>
    </article>
  );
};

// Syntax-Highlighted Code Block
const CodeBlock: React.FC<{ language: string; code: string }> = ({ language, code }) => {
  const [copied, setCopied] = useState(false);
  const toast = useToast();

  const handleCopyCode = () => {
    navigator.clipboard.writeText(code);
    setCopied(true);
    toast.success('Code copied to clipboard');
    setTimeout(() => setCopied(false), 2000);
  };

  return (
    <div className="code-block-wrapper">
      <div className="code-header">
        <span className="code-language">{language || 'code'}</span>
        <button className="code-copy-btn" onClick={handleCopyCode} title="Copy code snippet">
          {copied ? <Check size={12} color="#10b981" /> : <Copy size={12} />}
          <span>{copied ? 'Copied' : 'Copy'}</span>
        </button>
      </div>
      <pre>
        <code>{code}</code>
      </pre>
    </div>
  );
};

export const ThinkingMessage: React.FC = () => {
  return (
    <article className="message-row assistant thinking">
      <div className="message-avatar assistant">
        <Sparkles size={16} />
      </div>
      <div className="message-body">
        <div className="message-meta-header">
          <span className="author-name">RAG Based Chatbot</span>
        </div>
        <div className="thinking-indicator">
          <div className="thinking-dots">
            <div className="thinking-dot" />
            <div className="thinking-dot" />
            <div className="thinking-dot" />
          </div>
          <span>Retrieving semantic vector embeddings & synthesizing answer...</span>
        </div>
      </div>
    </article>
  );
};
