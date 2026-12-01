import 'package:flutter/material.dart';
import 'package:provider/provider.dart';

import '../providers/app_state.dart';
import '../widgets/message_bubble.dart';
import '../widgets/voice_controls.dart';

class ChatScreen extends StatefulWidget {
  final VoidCallback onNavigateToVideos;

  const ChatScreen({super.key, required this.onNavigateToVideos});

  @override
  State<ChatScreen> createState() => _ChatScreenState();
}

class _ChatScreenState extends State<ChatScreen> {
  final TextEditingController _controller = TextEditingController();
  final ScrollController _scrollController = ScrollController();

  final List<String> _quickPrompts = const [
    'Explain TCP 3-way handshake with a diagram',
    'Calculate CIDR details for 192.168.10.0/26',
    'Run Dijkstra from node u for [[u,v,2],[u,w,5],[v,w,1],[v,x,3],[w,x,2]]',
    'ما الفرق بين Transmission Delay و Propagation Delay؟',
  ];

  @override
  void dispose() {
    _controller.dispose();
    _scrollController.dispose();
    super.dispose();
  }

  void _scrollToBottom() {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (_scrollController.hasClients) {
        _scrollController.animateTo(
          _scrollController.position.maxScrollExtent,
          duration: const Duration(milliseconds: 280),
          curve: Curves.easeOut,
        );
      }
    });
  }

  Future<void> _send(AppState state) async {
    final text = _controller.text.trim();
    if (text.isEmpty || state.isSendingChat) return;
    _controller.clear();
    _scrollToBottom();
    await state.sendChatMessage(text);
    _scrollToBottom();
  }

  Future<void> _toggleMic(AppState state) async {
    if (state.isListening) {
      state.isListening = false;
      state.listeningStatus = 'Processing voice...';
      setState(() {});
      final transcribed = await state.speechService.stopListening(
        api: state.api,
        language: state.language,
      );
      if (transcribed != null && transcribed.trim().isNotEmpty) {
        _controller.text = transcribed.trim();
      }
      state.listeningStatus = '';
      setState(() {});
    } else {
      final started = await state.speechService.startListening(
        language: state.language,
        onResult: (words) {
          if (words.isNotEmpty) {
            _controller.text = words;
            _controller.selection = TextSelection.fromPosition(
              TextPosition(offset: _controller.text.length),
            );
          }
        },
        onStatus: (msg) {
          if (mounted) {
            setState(() {
              state.listeningStatus = msg;
            });
          }
        },
      );
      if (mounted) {
        setState(() {
          state.isListening = started;
        });
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final state = context.watch<AppState>();
    final scheme = Theme.of(context).colorScheme;

    return Scaffold(
      appBar: AppBar(
        title: const Text('Net.ai — NES 312 Tutor'),
        actions: [
          IconButton(
            tooltip: state.ttsEnabled ? 'Voice Readout: ON' : 'Voice Readout: OFF',
            icon: Icon(
              state.ttsEnabled ? Icons.volume_up_rounded : Icons.volume_off_rounded,
            ),
            onPressed: () => state.setTtsEnabled(!state.ttsEnabled),
          ),
          IconButton(
            tooltip: 'Clear chat',
            icon: const Icon(Icons.delete_sweep_outlined),
            onPressed: state.clearChat,
          ),
        ],
      ),
      body: Column(
        children: [
          if (state.listeningStatus.isNotEmpty)
            MaterialBanner(
              content: Text(state.listeningStatus),
              leading: const Icon(Icons.graphic_eq),
              actions: [
                TextButton(
                  onPressed: () => _toggleMic(state),
                  child: const Text('Stop'),
                ),
              ],
            ),
          SingleChildScrollView(
            scrollDirection: Axis.horizontal,
            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
            child: Row(
              children: _quickPrompts
                  .map(
                    (prompt) => Padding(
                      padding: const EdgeInsets.only(right: 8),
                      child: ActionChip(
                        label: Text(
                          prompt,
                          maxLines: 1,
                          overflow: TextOverflow.ellipsis,
                        ),
                        onPressed: state.isSendingChat
                            ? null
                            : () {
                                _controller.text = prompt;
                                _send(state);
                              },
                      ),
                    ),
                  )
                  .toList(),
            ),
          ),
          Expanded(
            child: ListView.builder(
              controller: _scrollController,
              padding: const EdgeInsets.symmetric(vertical: 8),
              itemCount: state.messages.length,
              itemBuilder: (ctx, idx) {
                final msg = state.messages[idx];
                return MessageBubble(
                  message: msg,
                  onSpeak: () => state.speechService.speak(msg.content, state.language),
                  onOpenVideo: (_) => widget.onNavigateToVideos(),
                );
              },
            ),
          ),
          if (state.isSendingChat)
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 6),
              child: Row(
                children: [
                  const SizedBox(
                    width: 18,
                    height: 18,
                    child: CircularProgressIndicator(strokeWidth: 2),
                  ),
                  const SizedBox(width: 10),
                  Text(
                    'Net.ai is thinking & checking course material...',
                    style: Theme.of(context).textTheme.bodySmall,
                  ),
                ],
              ),
            ),
          SafeArea(
            top: false,
            child: Container(
              padding: const EdgeInsets.fromLTRB(12, 8, 12, 12),
              decoration: BoxDecoration(
                color: scheme.surfaceContainerLow,
                border: Border(top: BorderSide(color: scheme.outlineVariant)),
              ),
              child: Row(
                children: [
                  VoiceMicButton(
                    isListening: state.isListening,
                    onPressed: () => _toggleMic(state),
                  ),
                  const SizedBox(width: 8),
                  Expanded(
                    child: TextField(
                      controller: _controller,
                      minLines: 1,
                      maxLines: 4,
                      textInputAction: TextInputAction.send,
                      onSubmitted: (_) => _send(state),
                      decoration: InputDecoration(
                        hintText: state.language == 'ar'
                            ? 'اسأل عن شبكات الحاسوب (NES 312)...'
                            : 'Ask about NES 312 (subnetting, TCP, routing)...',
                        filled: true,
                        fillColor: scheme.surface,
                        border: OutlineInputBorder(
                          borderRadius: BorderRadius.circular(24),
                          borderSide: BorderSide.none,
                        ),
                        contentPadding: const EdgeInsets.symmetric(
                          horizontal: 16,
                          vertical: 12,
                        ),
                      ),
                    ),
                  ),
                  const SizedBox(width: 8),
                  IconButton.filled(
                    onPressed: state.isSendingChat ? null : () => _send(state),
                    tooltip: 'Send',
                    icon: const Icon(Icons.send_rounded),
                  ),
                ],
              ),
            ),
          ),
        ],
      ),
    );
  }
}
