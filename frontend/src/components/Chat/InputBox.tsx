import React, { useRef, useEffect, useState } from 'react';
import {
  ArrowUp,
  Paperclip,
  Globe,
  FileText,
  X,
  Loader2,
  Sparkles,
  Square,
  Mic,
  MicOff,
  Check,
  ChevronDown,
} from 'lucide-react';
import { useChat } from '../../context/ChatContext';
import { useVoice } from '../../context/VoiceContext';
import { useToast } from '../../context/ToastContext';
import type { StudyMode } from '../../types';
import './InputBox.css';

const STUDY_MODE_OPTIONS: { value: StudyMode; label: string; title: string }[] = [
  { value: 'normal', label: 'Normal', title: 'Standard citation-backed answer' },
  { value: '2marks', label: '2M', title: '2-Mark Exam Answer (crisp definition + bullets)' },
  { value: '5marks', label: '5M', title: '5-Mark Exam Answer (structured short answer)' },
  { value: '10marks', label: '10M', title: '10-Mark Exam Answer (detailed long answer)' },
  { value: 'quiz', label: 'Quiz', title: 'Active Study Mode (3 MCQs + 2 Viva questions)' },
];

interface InputBoxProps {
  initialValue?: string;
  onSend: (text: string) => void;
  onOpenDocDrawer: () => void;
}

export const InputBox: React.FC<InputBoxProps> = ({
  initialValue = '',
  onSend,
  onOpenDocDrawer,
}) => {
  const {
    activeDocument,
    setActiveDocument,
    studyMode,
    setStudyMode,
    uploadDocument,
    isUploading,
    isGenerating,
  } = useChat();

  const toast = useToast();
  const [input, setInput] = useState(initialValue);
  const [useSearch, setUseSearch] = useState(false);
  const [selectedModel, setSelectedModel] = useState<'gemini' | 'groq'>('gemini');
  const [isModelMenuOpen, setIsModelMenuOpen] = useState(false);

  const baseInputBeforeVoiceRef = useRef<string>('');
  const textareaRef = useRef<HTMLTextAreaElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const modelMenuRef = useRef<HTMLDivElement>(null);

  const {
    isListening,
    liveTranscript,
    isSttSupported,
    startListening,
    stopListening,
  } = useVoice();

  // Sync initialValue
  useEffect(() => {
    if (initialValue) {
      setInput(initialValue);
      if (textareaRef.current) {
        textareaRef.current.focus();
      }
    }
  }, [initialValue]);

  // Auto-resize textarea
  useEffect(() => {
    if (textareaRef.current) {
      textareaRef.current.style.height = 'auto';
      textareaRef.current.style.height = `${Math.min(textareaRef.current.scrollHeight, 180)}px`;
    }
  }, [input]);

  // Click outside model menu to close
  useEffect(() => {
    const handleClickOutside = (e: MouseEvent) => {
      if (modelMenuRef.current && !modelMenuRef.current.contains(e.target as Node)) {
        setIsModelMenuOpen(false);
      }
    };
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, []);

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSubmit();
    }
  };

  const handleSubmit = () => {
    if (!input.trim() || isGenerating) return;
    if (isListening) {
      stopListening();
    }
    onSend(input.trim());
    setInput('');
    baseInputBeforeVoiceRef.current = '';
    if (textareaRef.current) {
      textareaRef.current.style.height = 'auto';
    }
  };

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

  // Toggle voice recognition with smooth live transcription
  const handleToggleVoice = () => {
    if (isListening) {
      stopListening();
      toast.info('Voice listening paused');
    } else {
      baseInputBeforeVoiceRef.current = input.trim();
      startListening((transcript) => {
        const base = baseInputBeforeVoiceRef.current;
        const newText = base ? `${base} ${transcript}` : transcript;
        setInput(newText);
        if (textareaRef.current) {
          textareaRef.current.scrollTop = textareaRef.current.scrollHeight;
        }
      });
      toast.info('Voice Assistant listening...');
    }
  };

  return (
    <div className="input-capsule-wrapper">
      <div className={`input-capsule ${isListening ? 'listening-glow' : ''}`}>
        {/* Attached Document Chip */}
        {activeDocument && (
          <div className="attached-doc-chip" onClick={onOpenDocDrawer} title="View attached document knowledge">
            <div className="doc-chip-left">
              <FileText size={13} />
              <span className="doc-chip-filename">{activeDocument.filename}</span>
              <span className={`doc-status-badge ${activeDocument.status}`}>
                {activeDocument.status === 'ready'
                  ? 'Ready ✓'
                  : activeDocument.status === 'failed'
                  ? 'Failed'
                  : 'Indexing...'}
              </span>
            </div>
            <button
              className="detach-btn"
              title="Detach document from chat"
              onClick={(e) => {
                e.stopPropagation();
                setActiveDocument(null);
                toast.info('Document detached from prompt');
              }}
            >
              <X size={13} />
            </button>
          </div>
        )}

        {/* Voice Listening Active Wave Banner */}
        {isListening && (
          <div className="voice-listening-banner">
            <div className="voice-banner-left">
              <span className="voice-pulse-ring" />
              <div className="voice-banner-text-group">
                <span className="voice-listening-title">Listening to voice...</span>
                <span className="voice-listening-preview">
                  {liveTranscript ? `"${liveTranscript}"` : 'Speak clearly into your microphone...'}
                </span>
              </div>
            </div>
            <div className="voice-banner-right">
              <div className="voice-wave-bars">
                <span className="wave-bar bar-1" />
                <span className="wave-bar bar-2" />
                <span className="wave-bar bar-3" />
                <span className="wave-bar bar-4" />
                <span className="wave-bar bar-5" />
              </div>
              <button
                type="button"
                className="voice-banner-done-btn"
                onClick={stopListening}
                title="Finish speaking"
              >
                <Check size={12} />
                <span>Done</span>
              </button>
            </div>
          </div>
        )}

        {/* Text Area */}
        <textarea
          ref={textareaRef}
          className="chat-textarea"
          rows={1}
          placeholder={
            isListening
              ? "Transcribing your speech in real-time..."
              : activeDocument
              ? `Ask about "${activeDocument.filename}" (or click Voice)...`
              : "Ask RAG Based Chatbot anything, speak with Voice Assistant, or drop a PDF..."
          }
          value={input}
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={handleKeyDown}
          disabled={isGenerating}
        />

        {/* Bottom Toolbar */}
        <div className="input-toolbar">
          <div className="toolbar-left">
            <input
              ref={fileInputRef}
              type="file"
              accept="application/pdf"
              style={{ display: 'none' }}
              onChange={handleFileChange}
            />
            <button
              type="button"
              className="tool-icon-btn"
              onClick={() => fileInputRef.current?.click()}
              title="Attach PDF for grounded RAG"
              disabled={isUploading}
            >
              {isUploading ? (
                <Loader2 size={13} className="spin" />
              ) : (
                <Paperclip size={13} />
              )}
              <span>{isUploading ? 'Indexing...' : 'Attach PDF'}</span>
            </button>

            {/* Voice Assistant Microphone Button */}
            {isSttSupported && (
              <button
                type="button"
                className={`tool-icon-btn voice-btn ${isListening ? 'active-listening' : ''}`}
                onClick={handleToggleVoice}
                title={isListening ? "Stop listening" : "Speak to RAG Based Chatbot Voice Assistant"}
                disabled={isGenerating}
              >
                {isListening ? (
                  <MicOff size={13} color="#ef4444" />
                ) : (
                  <Mic size={13} color="var(--accent-primary)" />
                )}
                <span>{isListening ? 'Stop' : 'Voice'}</span>
              </button>
            )}

            <button
              type="button"
              className={`tool-icon-btn ${useSearch ? 'active' : ''}`}
              onClick={() => setUseSearch(!useSearch)}
              title="Enable Deep Semantic Reasoning"
            >
              <Globe size={13} />
              <span>Deep Search</span>
            </button>

            {/* BTech Exam / Active Study Mode Selector */}
            <div style={{ display: 'inline-flex', alignItems: 'center', gap: '2px', marginLeft: '4px' }}>
              {STUDY_MODE_OPTIONS.map((opt) => (
                <button
                  key={opt.value}
                  type="button"
                  className={`tool-icon-btn ${studyMode === opt.value ? 'active' : ''}`}
                  onClick={() => setStudyMode(opt.value)}
                  title={opt.title}
                  style={{ padding: '4px 7px', fontSize: '11px' }}
                >
                  <span>{opt.label}</span>
                </button>
              ))}
            </div>
          </div>

          <div className="toolbar-right">
            {/* Model Selector Pill */}
            <div className="model-selector-wrapper" ref={modelMenuRef}>
              <button
                type="button"
                className="model-tag-btn"
                onClick={() => setIsModelMenuOpen(!isModelMenuOpen)}
                title="Select active inference model"
              >
                <Sparkles size={11} color="var(--accent-primary)" />
                <span>{selectedModel === 'gemini' ? 'Gemini Flash' : 'Groq Llama-3'}</span>
                <ChevronDown size={11} />
              </button>

              {isModelMenuOpen && (
                <div className="model-dropdown-menu">
                  <div
                    className={`model-option ${selectedModel === 'gemini' ? 'selected' : ''}`}
                    onClick={() => {
                      setSelectedModel('gemini');
                      setIsModelMenuOpen(false);
                      toast.info('Model switched to Gemini Flash RAG');
                    }}
                  >
                    <div className="model-option-info">
                      <span className="model-option-name">Gemini 2.5 Flash</span>
                      <span className="model-option-desc">Multimodal RAG with real-time awareness</span>
                    </div>
                    {selectedModel === 'gemini' && <Check size={13} color="var(--accent-primary)" />}
                  </div>

                  <div
                    className={`model-option ${selectedModel === 'groq' ? 'selected' : ''}`}
                    onClick={() => {
                      setSelectedModel('groq');
                      setIsModelMenuOpen(false);
                      toast.info('Model switched to Groq Llama-3');
                    }}
                  >
                    <div className="model-option-info">
                      <span className="model-option-name">Groq Llama-3 8B</span>
                      <span className="model-option-desc">Ultra-fast low-latency token streaming</span>
                    </div>
                    {selectedModel === 'groq' && <Check size={13} color="var(--accent-primary)" />}
                  </div>
                </div>
              )}
            </div>

            {/* Send Button */}
            <button
              type="button"
              className="send-btn"
              onClick={handleSubmit}
              disabled={!input.trim() || isGenerating}
              title={isGenerating ? 'Generating response...' : 'Send message (Enter)'}
              aria-label="Send message"
            >
              {isGenerating ? <Square size={13} /> : <ArrowUp size={15} />}
            </button>
          </div>
        </div>
      </div>

      <div className="input-disclaimer">
        RAG Based Chatbot 3.0 provides grounded answers. Always verify critical facts against citations.
      </div>
    </div>
  );
};
