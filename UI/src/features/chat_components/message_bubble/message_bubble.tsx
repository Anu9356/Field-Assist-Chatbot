import React, { useState } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import remarkMath from 'remark-math';
import rehypeKatex from 'rehype-katex';
import clsx from 'clsx';
import { use_chat } from '../../../context/chat_context';
import { type Message } from '../../../types/index';
import { use_voice } from '../../../context/voice_context';
import { CodeBlock } from '../code_block';
import { CitationInline } from '../citation_inline';
import { FeedbackModal } from '../feedback_modal/feedback_modal';
import { ClarificationChips } from '../clarification_chips/clarification_chips';
import styles from './message_bubble.module.css'; 

import { 
  Volume2, 
  StopCircle, 
  Clipboard, 
  Check, 
  AlertTriangle, 
  ChevronDown, 
  ChevronRight, 
  BookOpen, 
  ThumbsUp, 
  ThumbsDown 
} from 'lucide-react';

interface MessageBubbleProps {
  message: Message;
}

export const MessageBubble: React.FC<MessageBubbleProps> = ({ message }) => {
  const is_user = message.role === 'user';
  const { speak, is_speaking, stop_listening } = use_voice();
  const { set_viewing_citation, submit_feedback } = use_chat();
  const [copied, setCopied] = useState(false);
  const [sourcesOpen, setSourcesOpen] = useState(false);
  const [showFeedbackModal, setShowFeedbackModal] = useState(false);

  // 1. SAFELY PROCESS CITATIONS
  const processed_content = message.content.replace(
    /\[(\d+)\]/g, 
    '[$1](citation:$1)' 
  );

  const handle_play = () => { stop_listening(); speak(message.content); };
  
  const copy_message = () => { 
    navigator.clipboard.writeText(message.content); 
    setCopied(true); 
    setTimeout(() => setCopied(false), 2000); 
  };

  const handlePositive = () => { submit_feedback(message.id, 'positive'); };
  const handleNegative = () => { setShowFeedbackModal(true); };
  
  const is_low_confidence = message.confidence_score !== undefined && message.confidence_score < 0.7;

  return (
    <div className={clsx(styles.container, is_user ? styles.justifyEnd : styles.justifyStart)}>
      
      {!is_user && (
        <div className={styles.avatar}>
          <span className="text-xs">🤖</span>
        </div>
      )}

      <div className={clsx(styles.bubble, is_user ? styles.userBubble : styles.aiBubble)}>
        
        {/* Low Confidence Warning */}
        {!is_user && is_low_confidence && (
          <div className={styles.warning}>
            <AlertTriangle size={14} />
            <span>Low confidence response. Please verify with sources.</span>
          </div>
        )}

        {/* MAIN CONTENT */}
        <div className={styles.content}>
          <div className={clsx(styles.markdown, is_user && "prose-invert")}>
            <ReactMarkdown 
              remarkPlugins={[remarkGfm, remarkMath]}
              rehypePlugins={[rehypeKatex]}
              components={{
                // Code Block Handler
                code({ node, className, children, ...props }) {
                  const match = /language-(\w+)/.exec(className || '');
                  const isInline = !match && !String(children).includes('\n');
                  
                  if (isInline) {
                     return <code className="bg-gray-100 dark:bg-gray-700 text-red-500 font-mono px-1 py-0.5 rounded text-xs" {...props}>{children}</code>
                  }
                  return <CodeBlock language={match ? match[1] : 'text'} value={String(children).replace(/\n$/, '')} />;
                },
                // Table Handler
                table: ({node, ...props}) => <div className="overflow-x-auto my-4 border rounded-lg"><table className="min-w-full divide-y divide-gray-300 dark:divide-gray-700" {...props} /></div>,
                th: ({node, ...props}) => <th className="px-3 py-2 bg-gray-50 dark:bg-gray-900 text-left text-xs font-semibold uppercase tracking-wider" {...props} />,
                td: ({node, ...props}) => <td className="px-3 py-2 text-sm border-t border-gray-100 dark:border-gray-700 whitespace-nowrap" {...props} />,
                // Link Handler (Citations)
                a: ({ href, children, ...props }) => {
                  if (href?.startsWith('citation:')) {
                    const id = href.split(':')[1];
                    return <CitationInline id={id} />;
                  }
                  return <a href={href} className="text-blue-500 hover:underline" target="_blank" rel="noopener noreferrer" {...props}>{children}</a>;
                }
              }}
            >
              {processed_content}
            </ReactMarkdown>
          </div>
        </div>

        {/* CLARIFICATION CHIPS */}
        {!is_user && message.suggestions && (
          <div className={styles.clarification}>
            <ClarificationChips suggestions={message.suggestions} />
          </div>
        )}

        {/* FOOTER ACTIONS */}
        {!is_user && (
          <div className={styles.footer}>
             <div className={styles.actionGroup}>
               <button onClick={copy_message} className={clsx(styles.iconBtn, copied && styles.active)}>
                 {copied ? <Check size={14}/> : <Clipboard size={14} />} <span>{copied ? 'Copied' : 'Copy'}</span>
               </button>
               <button onClick={handle_play} className={clsx(styles.iconBtn, styles.listen)}>
                 {is_speaking ? <StopCircle size={14} /> : <Volume2 size={14} />} <span>Listen</span>
               </button>
             </div>

             {/* Feedback Buttons */}
             <div className={styles.actionGroup}>
               <button 
                 onClick={handlePositive}
                 className={clsx(styles.iconBtn, styles.thumbsUp, message.feedback === 'positive' && styles.active)}
               >
                 <ThumbsUp size={14} />
               </button>
               <button 
                 onClick={handleNegative}
                 className={clsx(styles.iconBtn, styles.thumbsDown, message.feedback === 'negative' && styles.active)}
               >
                 <ThumbsDown size={14} />
               </button>
             </div>
          </div>
        )}

        {/* USED SOURCES ACCORDION */}
        {!is_user && message.citations && message.citations.length > 0 && (
          <div className={styles.sourcesSection}>
            <button 
              onClick={() => setSourcesOpen(!sourcesOpen)}
              className={styles.accordionHeader}
            >
              <div className="flex items-center gap-2">
                <BookOpen size={14} />
                <span>Used Sources ({message.citations.length})</span>
              </div>
              {sourcesOpen ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
            </button>
            
            {sourcesOpen && (
              <div className={styles.sourceList}>
                {message.citations.map((cit) => (
                  <button 
                    key={cit.id}
                    onClick={() => set_viewing_citation(cit)}
                    className={styles.sourceItem}
                  >
                    <div className={styles.sourceTitle}>
                      <span className={styles.docName}>{cit.doc_name}</span>
                      <span className={styles.pageTag}>Page {cit.page_number}</span>
                    </div>
                    <p className={styles.previewText}>"{cit.preview_text}"</p>
                  </button>
                ))}
              </div>
            )}
          </div>
        )}
      </div>

      {/* FEEDBACK MODAL */}
      <FeedbackModal 
        isOpen={showFeedbackModal} 
        onClose={() => setShowFeedbackModal(false)}
        onSubmit={(reason) => submit_feedback(message.id, 'negative', reason)}
      />
    </div>
  );
};