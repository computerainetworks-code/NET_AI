import 'package:flutter/material.dart';
import 'package:flutter_markdown/flutter_markdown.dart';

import '../models/chat_message.dart';

class MessageBubble extends StatelessWidget {
  final ChatMessage message;
  final VoidCallback? onSpeak;
  final void Function(String videoUrl)? onOpenVideo;

  const MessageBubble({
    super.key,
    required this.message,
    this.onSpeak,
    this.onOpenVideo,
  });

  @override
  Widget build(BuildContext context) {
    final isUser = message.role == 'user';
    final scheme = Theme.of(context).colorScheme;

    final bgColor = message.isError
        ? scheme.errorContainer
        : isUser
            ? scheme.primaryContainer
            : scheme.surfaceContainerHigh;
    final fgColor = message.isError
        ? scheme.onErrorContainer
        : isUser
            ? scheme.onPrimaryContainer
            : scheme.onSurface;

    return Align(
      alignment: isUser ? Alignment.centerRight : Alignment.centerLeft,
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 740),
        child: Card(
          elevation: 0,
          color: bgColor,
          margin: const EdgeInsets.symmetric(vertical: 6, horizontal: 10),
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.only(
              topLeft: const Radius.circular(18),
              topRight: const Radius.circular(18),
              bottomLeft: Radius.circular(isUser ? 18 : 4),
              bottomRight: Radius.circular(isUser ? 4 : 18),
            ),
          ),
          child: Padding(
            padding: const EdgeInsets.all(14),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    Icon(
                      isUser ? Icons.person_outline : Icons.hub_outlined,
                      size: 16,
                      color: fgColor.withOpacity(0.8),
                    ),
                    const SizedBox(width: 6),
                    Text(
                      isUser ? 'You' : 'Net.ai TA',
                      style: Theme.of(context).textTheme.labelMedium?.copyWith(
                            color: fgColor.withOpacity(0.85),
                            fontWeight: FontWeight.w600,
                          ),
                    ),
                    if (!isUser && onSpeak != null) ...[
                      const SizedBox(width: 8),
                      InkWell(
                        onTap: onSpeak,
                        borderRadius: BorderRadius.circular(12),
                        child: Padding(
                          padding: const EdgeInsets.all(4),
                          child: Icon(
                            Icons.volume_up_outlined,
                            size: 16,
                            color: fgColor.withOpacity(0.8),
                          ),
                        ),
                      ),
                    ],
                  ],
                ),
                const SizedBox(height: 8),
                MarkdownBody(
                  data: message.content,
                  selectable: true,
                  styleSheet: MarkdownStyleSheet.fromTheme(Theme.of(context)).copyWith(
                    p: TextStyle(color: fgColor, fontSize: 15, height: 1.45),
                    code: TextStyle(
                      backgroundColor: scheme.surface.withOpacity(0.7),
                      color: scheme.primary,
                      fontFamily: 'monospace',
                      fontSize: 13.5,
                    ),
                  ),
                ),
                if (message.imageUrls.isNotEmpty) ...[
                  const SizedBox(height: 12),
                  for (final url in message.imageUrls)
                    Padding(
                      padding: const EdgeInsets.only(bottom: 8),
                      child: GestureDetector(
                        onTap: () => _showZoomedImage(context, url),
                        child: ClipRRect(
                          borderRadius: BorderRadius.circular(12),
                          child: Container(
                            color: Colors.white,
                            child: Image.network(
                              url,
                              fit: BoxFit.contain,
                              errorBuilder: (_, err, __) => Padding(
                                padding: const EdgeInsets.all(12),
                                child: Text('Failed to load diagram: $url'),
                              ),
                            ),
                          ),
                        ),
                      ),
                    ),
                ],
                if (message.videoUrls.isNotEmpty) ...[
                  const SizedBox(height: 10),
                  Wrap(
                    spacing: 8,
                    runSpacing: 6,
                    children: [
                      for (final vUrl in message.videoUrls)
                        ActionChip(
                          avatar: const Icon(Icons.play_circle_fill, size: 18),
                          label: const Text('Play Generated Video'),
                          onPressed: onOpenVideo == null ? null : () => onOpenVideo!(vUrl),
                        ),
                    ],
                  ),
                ],
                if (message.sources.isNotEmpty) ...[
                  const SizedBox(height: 10),
                  Wrap(
                    spacing: 6,
                    runSpacing: 6,
                    children: [
                      for (final src in message.sources)
                        Chip(
                          visualDensity: VisualDensity.compact,
                          avatar: const Icon(Icons.menu_book_outlined, size: 14),
                          label: Text(
                            '${src.source} (p. ${src.page})',
                            style: const TextStyle(fontSize: 11.5),
                          ),
                        ),
                    ],
                  ),
                ],
              ],
            ),
          ),
        ),
      ),
    );
  }

  void _showZoomedImage(BuildContext context, String url) {
    showDialog<void>(
      context: context,
      builder: (ctx) => Dialog(
        child: InteractiveViewer(
          minScale: 0.5,
          maxScale: 4.0,
          child: Container(
            color: Colors.white,
            padding: const EdgeInsets.all(8),
            child: Image.network(url, fit: BoxFit.contain),
          ),
        ),
      ),
    );
  }
}
