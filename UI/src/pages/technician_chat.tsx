import React, { useState, useEffect } from 'react';
import clsx from 'clsx';
import { Menu } from 'lucide-react'; // Import Menu icon
import { use_chat } from '../context/chat_context';
import { MessageBubble } from '../features/chat_components/message_bubble/message_bubble';
import { MicTrigger } from '../features/voice_components/mic_trigger';
import { use_voice } from '../context/voice_context';
import { ChatSidebar } from '../features/chat_components/chat_sidebar';
import { SourceViewer } from '../features/chat_components/source_viewer';
import { ThinkingBubble } from '../features/chat_components/thinking_bubble/thinking_bubble';

export const TechnicianChat = () => {
  const { messages, is_thinking, send_message } = use_chat();
  const { transcript, is_listening } = use_voice();
  const [input, setInput] = useState('');
  
  // State for Mobile Sidebar toggle
  const [isSidebarOpen, setIsSidebarOpen] = useState(false);

  useEffect(() => {
    if (is_listening) {
      setInput(transcript);
    }
  }, [transcript, is_listening]);

  const handle_send = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!input.trim()) return;
    const temp = input;
    setInput('');
    await send_message(temp);
  };

  return (
    <div className="flex h-screen bg-gray-50 dark:bg-gray-900 overflow-hidden">
      
      {/* 1. The Sidebar (Left Panel) */}
      <ChatSidebar 
        is_mobile_open={isSidebarOpen} 
        on_close={() => setIsSidebarOpen(false)} 
      />

      {/* 2. Main Content Area (Right Panel) */}
      <div className="flex-1 flex flex-col min-w-0 h-full">
        
        {/* Header */}
        <header className="flex-shrink-0 h-16 bg-white dark:bg-gray-800 shadow-sm border-b border-gray-200 dark:border-gray-700 flex items-center px-4 justify-between z-10">
          <div className="flex items-center gap-3">
            {/* Mobile Menu Button */}
            <button 
              className="md:hidden p-2 -ml-2 text-gray-600 hover:bg-gray-100 rounded-lg"
              onClick={() => setIsSidebarOpen(true)}
            >
              <Menu className="w-6 h-6" />
            </button>
            <h1 className="text-lg font-bold text-gray-800 dark:text-white">AI Assistant</h1>
          </div>
        </header>

        {/* Chat Area (Scrollable) */}
        <main className="flex-1 overflow-y-auto p-4 md:p-6 scroll-smooth">
          <div className="max-w-3xl mx-auto space-y-6">
            {messages.length === 0 && (
              <div className="text-center mt-20">
                <div className="w-16 h-16 bg-blue-100 dark:bg-blue-900/30 rounded-2xl mx-auto flex items-center justify-center mb-4">
                  <span className="text-2xl">👋</span>
                </div>
                <h2 className="text-xl font-semibold text-gray-800 dark:text-white mb-2">
                  Welcome back, Technician
                </h2>
                <p className="text-gray-500 max-w-sm mx-auto">
                  I can help you with manuals, safety protocols, and troubleshooting steps.
                </p>
              </div>
            )}
            
            {messages.map((msg) => (
              <MessageBubble key={msg.id} message={msg} />
            ))}

            {/* {is_thinking && (
              <div className="flex items-center gap-2 text-gray-500 text-sm ml-4">
                <span className="animate-bounce">●</span>
                <span className="animate-bounce delay-100">●</span>
                <span className="animate-bounce delay-200">●</span>
                <span>Thinking...</span>
              </div>
            )} */}
            {is_thinking && <ThinkingBubble />}
            
            {/* Invisible div to scroll to bottom could go here */}
          </div>
        </main>

        {/* Footer Input */}
        <footer className="flex-shrink-0 p-4 bg-white dark:bg-gray-800 border-t border-gray-200 dark:border-gray-700">
          <div className="max-w-3xl mx-auto flex gap-2 items-end">
            <div className="mb-1">
               <MicTrigger on_result={(text) => setInput(text)} />
            </div>
            <form onSubmit={handle_send} className="flex-1 flex gap-2">
              <input
                type="text"
                value={input}
                onChange={(e) => setInput(e.target.value)}
                disabled={is_thinking || is_listening}
                placeholder={is_listening ? "Listening..." : "Ask a question..."}
                className={clsx(
                  "flex-1 p-3 rounded-xl border focus:outline-none focus:ring-2 shadow-sm transition-all",
                  is_listening 
                    ? "border-red-300 bg-red-50 text-gray-800"
                    : "border-gray-300 dark:border-gray-600 bg-gray-50 dark:bg-gray-700 dark:text-white focus:ring-blue-500 focus:bg-white dark:focus:bg-gray-800"
                )}
              />
              <button 
                type="submit"
                disabled={is_thinking || !input.trim()}
                className="bg-brand-primary text-white px-6 py-2 rounded-xl font-medium shadow-sm hover:bg-blue-700 disabled:opacity-50 transition-all"
              >
                {is_thinking ? 'Wait...' : 'Send'}
              </button>
            </form>
          </div>
        </footer>

      </div>
      {/* 3. Add Source Viewer here (It's fixed position, so it overlays) */}
      <SourceViewer />
    </div>
  );
};