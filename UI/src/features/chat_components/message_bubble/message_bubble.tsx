import React, { useState } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import remarkMath from 'remark-math';
import rehypeKatex from 'rehype-katex';
import clsx from 'clsx';
import { use_chat } from '../../../context/chat_context';
import { type Message } from '../../../types/index';
import { use_voice } from '../../../context/voice_context';
import { CodeBlock } from '../code_block/code_block';
import { CitationInline } from '../citation_inline/citation_inline';
import { FeedbackModal } from '../feedback_modal/feedback_modal';
import { ClarificationChips } from '../clarification_chips/clarification_chips';
import { DiagramViewer } from '../../../components/DiagramViewer';
import { ComparisonPanel } from '../comparison_panel/comparison_panel';
import { ProcedureViewer, ProcedureStep } from '../procedure_viewer/procedure_viewer';
import styles from './message_bubble.module.css'; 

import { 
  Volume2, StopCircle, Clipboard, Check, AlertTriangle, 
  ChevronDown, ChevronRight, BookOpen, ThumbsUp, ThumbsDown, Activity,
  Bookmark as BookmarkIcon, BookmarkCheck
} from 'lucide-react';

interface MessageBubbleProps {
  message: Message;
}

/**
 * *
 *  * Message Bubble functionality.
 *  * @param {any} { message } - The { message } parameter.
 *  * @returns {any} The computed result.
 */
export const MessageBubble: React.FC<MessageBubbleProps> = ({ message }) => {
  const is_user = message.role === 'user';
  const { speak, cancel, is_speaking, activeMessageId } = use_voice();
  const { set_viewing_citation, submit_feedback, bookmark_message, unbookmark_message, highlighted_message_id } = use_chat();
  const [copied, setCopied] = useState(false);
  const [sourcesOpen, setSourcesOpen] = useState(false);
  const [analysisOpen, setAnalysisOpen] = useState(false);
  const [showFeedbackModal, setShowFeedbackModal] = useState(false);
  const [diagramOpen, setDiagramOpen] = useState(false); // EPIC-04

  const isThisBubbleSpeaking = is_speaking && activeMessageId === message.id;
  const processed_content = message.content.replace(/\[(\d+)\]/g, '[$1](citation:$1)');

  const handle_play = () => { isThisBubbleSpeaking ? cancel() : speak(message.content, message.id); };
  
  const copy_message = () => { 
    navigator.clipboard.writeText(message.content); 
    setCopied(true); 
    setTimeout(() => setCopied(false), 2000); 
  };

  const handlePositive = () => { submit_feedback(message.id, 'positive'); };
  const handleNegative = () => { setShowFeedbackModal(true); };
  
  const handleBookmark = () => {
    if (message.bookmarked) unbookmark_message(message);
    else bookmark_message(message);
  };

  return (
    <div
      id={`message-${message.server_id ?? message.id}`}
      className={clsx(
        styles.container,
        is_user ? styles.justifyEnd : styles.justifyStart,
        highlighted_message_id && (highlighted_message_id === (message.server_id ?? message.id)) && styles.highlight
      )}
    >
      
      {!is_user && (
        <div className={clsx(
          styles.avatar, 
          "bg-indigo-100 dark:bg-indigo-900 border-indigo-200 dark:border-indigo-800 text-indigo-700 dark:text-indigo-300"
        )}>
          <span className="text-xs">🤖</span>
        </div>
      )}

      <div className={clsx(
        styles.bubble,
        is_user 
          ? "bg-blue-600 dark:bg-blue-600 text-white" 
          : "bg-white dark:bg-gray-800 text-gray-800 dark:text-gray-200 border-gray-200 dark:border-gray-700",
        is_user ? styles.userBubble : styles.aiBubble
      )}>
        
        {!is_user && message.confidence_score !== undefined && (
          <div className={clsx(
            styles.confidenceBadge,
            message.confidence_score >= 0.8 ? styles.confidenceHigh :
            message.confidence_score >= 0.6 ? styles.confidenceMedium :
            styles.confidenceLow,
            "mb-2"
          )}>
            {message.confidence_score < 0.6 && <AlertTriangle size={12} />}
            <span>{Math.round(message.confidence_score * 100)}% Confidence</span>
            {message.confidence_reason && (
              <span className={styles.reasoning}>— {message.confidence_reason}</span>
            )}
          </div>
        )}

        <div className={styles.content}>
          <div className={clsx(styles.markdown, is_user ? "prose-invert text-white" : "text-gray-800 dark:text-gray-200")}>
            <ReactMarkdown 
              remarkPlugins={[remarkGfm, remarkMath]}
              rehypePlugins={[rehypeKatex]}
              components={{
                code({ node, className, children, ...props }) {
                  const match = /language-(\w+)/.exec(className || '');
                  const isInline = !match && !String(children).includes('\n');
                  if (isInline) {
                     return <code className="bg-gray-100 dark:bg-gray-700 text-red-500 dark:text-red-400 font-mono px-1 py-0.5 rounded text-xs" {...props}>{children}</code>
                  }
                  return <CodeBlock language={match ? match[1] : 'text'} value={String(children).replace(/\n$/, '')} />;
                },
                table: ({node, ...props}) => <div className="overflow-x-auto my-4 border border-gray-200 dark:border-gray-700 rounded-lg"><table className="min-w-full divide-y divide-gray-300 dark:divide-gray-700" {...props} /></div>,
                th: ({node, ...props}) => <th className="px-3 py-2 bg-gray-50 dark:bg-gray-900 text-left text-xs font-semibold uppercase tracking-wider text-gray-700 dark:text-gray-300" {...props} />,
                td: ({node, ...props}) => <td className="px-3 py-2 text-sm border-t border-gray-100 dark:border-gray-700 whitespace-nowrap text-gray-600 dark:text-gray-400" {...props} />,
                ol: ({node, children, ...props}) => {
                  if (!is_user) {
                    return <ProcedureViewer citations={message.citations}>{children}</ProcedureViewer>;
                  }
                  return <ol className="list-decimal pl-5 my-3" {...props}>{children}</ol>;
                },
                ul: ({node, children, ...props}) => {
                  return <ul className="list-disc pl-5 my-3" {...props}>{children}</ul>;
                },
                li: ({node, children, ...props}) => {
                  if (!is_user) {
                    return <ProcedureStep {...props}>{children}</ProcedureStep>;
                  }
                  return <li className="mb-1" {...props}>{children}</li>;
                },
                a: ({ href, children, ...props }) => {
                  if (href?.startsWith('citation:')) {
                    const id = href.split(':')[1];
                    return <CitationInline id={id} />;
                  }
                  return <a href={href} className="text-blue-500 hover:underline dark:text-blue-400" target="_blank" rel="noopener noreferrer" {...props}>{children}</a>;
                },
                strong: ({node, ...props}) => <strong className="font-bold text-gray-900 dark:text-white" {...props} />,
                p: ({node, ...props}) => <p className="mb-3 last:mb-0 leading-relaxed" {...props} />
              }}
            >
              {processed_content}
            </ReactMarkdown>
          </div>
        </div>

        {!is_user && message.suggestions && (
          <div className={styles.clarification}>
            <ClarificationChips suggestions={message.suggestions} />
          </div>
        )}

        {/* EPIC-04: Diagram viewer trigger */}
        {!is_user && message.visual && !message.visual.needs_clarification && message.visual.results?.length > 0 && (
          <>
            <button
              onClick={() => setDiagramOpen(true)}
              className={clsx(
                styles.iconBtn,
                "mt-3 text-blue-600 dark:text-blue-400 hover:bg-blue-50 dark:hover:bg-blue-900/20 border border-blue-200 dark:border-blue-700 rounded-lg px-3 py-1.5 text-sm font-medium"
              )}
            >
              🗂️ View Diagram ({message.visual.results.length})
            </button>

            {diagramOpen && (
              <DiagramViewer
                visual={message.visual}
                onClose={() => setDiagramOpen(false)}
              />
            )}
          </>
        )}

        {/* EPIC-04: Clarification prompt when no equipment ID was found */}
        {!is_user && message.visual?.needs_clarification && (
          <div className="mt-3 flex items-start gap-2 text-sm text-amber-700 dark:text-amber-400 bg-amber-50 dark:bg-amber-900/20 border border-amber-200 dark:border-amber-700 rounded-lg p-3">
            <span>❓</span>
            <span>{message.visual.clarification_question}</span>
          </div>
        )}

        {/* Equipment Comparison Panel */}
        {!is_user && message.comparison && (
          <ComparisonPanel comparison={message.comparison} />
        )}


        {/* FOOTER ACTIONS */}
        {!is_user && (
          <div className={clsx(styles.footer, "border-gray-100 dark:border-gray-700")}>
              <div className={styles.actionGroup}>
                <button onClick={copy_message} className={clsx(styles.iconBtn, copied ? "text-green-600 bg-green-50 dark:bg-green-900/20" : "text-gray-500 dark:text-gray-400 hover:bg-gray-100 dark:hover:bg-gray-700")}>
                  {copied ? <Check size={14}/> : <Clipboard size={14} />} <span>{copied ? 'Copied' : 'Copy'}</span>
                </button>
                
                <button 
                  onClick={handle_play} 
                  className={clsx(
                    styles.iconBtn, 
                    isThisBubbleSpeaking 
                      ? "bg-blue-50 dark:bg-blue-900/20 text-blue-600 dark:text-blue-400 border border-blue-200 dark:border-blue-800" 
                      : "text-gray-500 dark:text-gray-400 hover:bg-gray-100 dark:hover:bg-gray-700"
                  )}
                >
                  {isThisBubbleSpeaking ? (
                    <>
                      <StopCircle size={14} className="fill-current" />
                      <span className="font-medium">Stop</span>
                      <div className="flex gap-0.5 items-end h-3 ml-1">
                        <span className="w-0.5 h-full bg-current animate-[bounce_1s_infinite]"></span>
                        <span className="w-0.5 h-2/3 bg-current animate-[bounce_1s_infinite_0.1s]"></span>
                        <span className="w-0.5 h-1/2 bg-current animate-[bounce_1s_infinite_0.2s]"></span>
                      </div>
                    </>
                  ) : (
                    <>
                      <Volume2 size={14} /> <span>Listen</span>
                    </>
                  )}
                </button>
              </div>

              <div className={styles.actionGroup}>
                <button
                  onClick={handleBookmark}
                  className={clsx(
                    styles.iconBtn,
                    message.bookmarked
                      ? "text-blue-600 bg-blue-50 dark:bg-blue-900/20"
                      : "text-gray-400 dark:text-gray-500 hover:text-blue-600"
                  )}
                  title={message.bookmarked ? "Remove bookmark" : "Bookmark this answer"}
                >
                  {message.bookmarked ? <BookmarkCheck size={14} /> : <BookmarkIcon size={14} />}
                </button>
                <button onClick={handlePositive} className={clsx(styles.iconBtn, message.feedback === 'positive' ? "text-green-600 bg-green-50 dark:bg-green-900/20" : "text-gray-400 dark:text-gray-500 hover:text-green-600")}>
                  <ThumbsUp size={14} />
                </button>
                <button onClick={handleNegative} className={clsx(styles.iconBtn, message.feedback === 'negative' ? "text-red-600 bg-red-50 dark:bg-red-900/20" : "text-gray-400 dark:text-gray-500 hover:text-red-600")}>
                  <ThumbsDown size={14} />
                </button>
              </div>
          </div>
        )}

        {/* Sources Accordion */}
        {!is_user && message.citations && message.citations.length > 0 && (
          <div className={clsx(styles.sourcesSection, "border-t border-gray-100 dark:border-gray-700 bg-gray-50/50 dark:bg-gray-800/30")}>
            <button 
              onClick={() => setSourcesOpen(!sourcesOpen)} 
              className={clsx(styles.accordionHeader, "text-gray-600 dark:text-gray-400 hover:bg-gray-100 dark:hover:bg-gray-700/50")}
            >
              <div className="flex items-center gap-2">
                <BookOpen size={14} className="text-blue-500" />
                <span className="font-medium text-xs uppercase tracking-wider">Used Sources ({message.citations.length})</span>
              </div>
              {sourcesOpen ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
            </button>
            
            {sourcesOpen && (
              <div className={styles.sourceList}>
                {message.citations.map((cit) => (
                  <button 
                    key={cit.id}
                    onClick={() => { set_viewing_citation(cit) }}
                    className={clsx(
                      styles.sourceItem, 
                      "bg-white dark:bg-gray-800 border border-gray-200 dark:border-gray-700 hover:border-blue-400 dark:hover:border-blue-500 shadow-sm text-left"
                    )}
                  >
                    <div className={styles.sourceTitle}>
                      <span className={clsx(styles.docName, "text-blue-600 dark:text-blue-400 font-medium")}>
                        {cit.doc_name} {cit.section && <span className="opacity-60 font-normal">| {cit.section}</span>}
                      </span>
                      <span className={clsx(styles.pageTag, "bg-gray-100 dark:bg-gray-700 text-gray-500 dark:text-gray-400 text-[10px]")}>
                        Page {cit.page_number}
                      </span>
                    </div>
                    <p className={clsx(styles.previewText, "text-gray-500 dark:text-gray-400 line-clamp-2 mt-1")}>
                      "{cit.preview_text}"
                    </p>
                  </button>
                ))}
              </div>
            )}
          </div>
        )}

        {!is_user && message.analysis && (
          <div className={clsx(styles.sourcesSection, "border-t border-gray-100 dark:border-gray-700 bg-gray-50/50 dark:bg-gray-800/30")}>
            <button 
              onClick={() => setAnalysisOpen(!analysisOpen)} 
              className={clsx(styles.accordionHeader, "text-gray-600 dark:text-gray-400 hover:bg-gray-100 dark:hover:bg-gray-700/50")}
            >
              <div className="flex items-center gap-2">
                <Activity size={14} className="text-purple-500" />
                <span className="font-medium text-xs uppercase tracking-wider">Agent Task Assessment</span>
              </div>
              {analysisOpen ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
            </button>
            
            {analysisOpen && (
              <div className="p-3 text-xs text-gray-600 dark:text-gray-400 font-mono bg-gray-100/50 dark:bg-gray-900/50 max-h-60 overflow-y-auto rounded-b-lg border-t border-gray-100 dark:border-gray-700">
                <ReactMarkdown 
                  remarkPlugins={[remarkGfm]}
                  components={{
                    p: ({node, ...props}) => <p className="mb-2 last:mb-0" {...props} />,
                    pre: ({node, ...props}) => <pre className="whitespace-pre-wrap break-words" {...props} />
                  }}
                >
                  {message.analysis}
                </ReactMarkdown>
              </div>
            )}
          </div>
        )}

      </div>

      <FeedbackModal 
        isOpen={showFeedbackModal} 
        onClose={() => setShowFeedbackModal(false)}
        onSubmit={(reason) => submit_feedback(message.id, 'negative', reason)}
      />
    </div>
  );
};
