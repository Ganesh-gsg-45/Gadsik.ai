import { useState, useEffect, useMemo } from 'react';
import { AuthProvider, useAuth } from './context/AuthContext';
import { ChatProvider, useChat } from './context/ChatContext';
import { VoiceProvider } from './context/VoiceContext';
import { ToastProvider, useToast } from './context/ToastContext';
import { Sidebar } from './components/Sidebar/Sidebar';
import { ChatArea } from './components/Chat/ChatArea';
import { DocumentDrawer } from './components/DocumentDrawer/DocumentDrawer';
import { DocumentSummaryModal } from './components/DocumentSummary/DocumentSummaryModal';
import { SourceInspector } from './components/SourceInspector/SourceInspector';
import { AuthModal } from './components/Auth/AuthModal';
import { SettingsModal } from './components/Settings/SettingsModal';
import { StarrySky } from './components/Background/StarrySky';
import type { CitationRef, RetrievedChunk, Document } from './types';
import './styles/theme.css';
import './styles/markdown.css';
import './App.css';

function MainApp() {
  const { token } = useAuth();
  const {
    messages,
    documents,
    activeDocument,
    setActiveDocument,
  } = useChat();
  const { addToast } = useToast();

  const [isSidebarOpen, setIsSidebarOpen] = useState(true);
  const [isDocDrawerOpen, setIsDocDrawerOpen] = useState(false);
  const [isInspectorOpen, setIsInspectorOpen] = useState(false);
  const [activeCitation, setActiveCitation] = useState<CitationRef | null>(null);
  const [summaryDoc, setSummaryDoc] = useState<Document | null>(null);
  const [isAuthModalOpen, setIsAuthModalOpen] = useState(false);
  const [isSettingsModalOpen, setIsSettingsModalOpen] = useState(false);
  const [theme, setTheme] = useState<'dark' | 'light'>('dark');

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme);
  }, [theme]);

  const toggleTheme = () => {
    setTheme((prev) => (prev === 'dark' ? 'light' : 'dark'));
  };

  // Keyboard shortcut: Ctrl+K for new chat
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        window.location.hash = '#new';
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, []);

  // Compute latest retrieved chunks from the latest assistant message that contains tool_results
  const latestRetrievedChunks: RetrievedChunk[] = useMemo(() => {
    for (let i = messages.length - 1; i >= 0; i--) {
      const msg = messages[i];
      if (msg.role === 'assistant' && msg.tool_results?.retrieved_chunks && msg.tool_results.retrieved_chunks.length > 0) {
        return msg.tool_results.retrieved_chunks;
      }
    }
    return [];
  }, [messages]);

  const handleCitationClick = (citation: CitationRef) => {
    setActiveCitation(citation);
    setIsInspectorOpen(true);
    addToast(`Viewing Source: Page ${citation.pageNumber}`, 'info');
  };

  const handleOpenSummary = (doc: Document) => {
    setActiveDocument(doc);
    setSummaryDoc(doc);
  };

  return (
    <div className="app-layout">
      <StarrySky />
      {/* 1. Left Sidebar */}
      <Sidebar
        isOpen={isSidebarOpen}
        onToggle={() => setIsSidebarOpen(!isSidebarOpen)}
        onOpenSettings={() => setIsSettingsModalOpen(true)}
        theme={theme}
        onToggleTheme={toggleTheme}
      />

      {/* 2. Center Chat & Workspace Area */}
      <ChatArea
        isSidebarOpen={isSidebarOpen}
        onToggleSidebar={() => setIsSidebarOpen(!isSidebarOpen)}
        onOpenDocDrawer={() => setIsDocDrawerOpen(true)}
        isInspectorOpen={isInspectorOpen}
        onToggleInspector={() => setIsInspectorOpen(!isInspectorOpen)}
        onCitationClick={handleCitationClick}
      />

      {/* 3. Right Source & Citations Inspector Panel */}
      <SourceInspector
        isOpen={isInspectorOpen}
        onClose={() => setIsInspectorOpen(false)}
        activeDocument={activeDocument}
        documents={documents}
        activeCitation={activeCitation}
        latestRetrievedChunks={latestRetrievedChunks}
        onSelectDocument={(doc) => {
          setActiveDocument(doc);
          addToast(`Active document set to "${doc.filename}"`, 'success');
        }}
        onOpenSummary={handleOpenSummary}
      />

      {/* Slide-over Document Drawer */}
      <DocumentDrawer
        isOpen={isDocDrawerOpen}
        onClose={() => setIsDocDrawerOpen(false)}
      />

      {/* Document Summary Modal (calls POST /documents/{id}/summarize) */}
      {summaryDoc && token && (
        <DocumentSummaryModal
          token={token}
          documentId={summaryDoc.id}
          documentName={summaryDoc.filename}
          onClose={() => setSummaryDoc(null)}
        />
      )}

      {/* Auth Modal */}
      <AuthModal
        isOpen={isAuthModalOpen}
        onClose={() => setIsAuthModalOpen(false)}
      />

      {/* Settings Modal */}
      <SettingsModal
        isOpen={isSettingsModalOpen}
        onClose={() => setIsSettingsModalOpen(false)}
        onOpenAuth={() => setIsAuthModalOpen(true)}
      />
    </div>
  );
}

export default function App() {
  return (
    <AuthProvider>
      <ChatProvider>
        <VoiceProvider>
          <ToastProvider>
            <MainApp />
          </ToastProvider>
        </VoiceProvider>
      </ChatProvider>
    </AuthProvider>
  );
}
