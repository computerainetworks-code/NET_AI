import 'package:flutter/material.dart';

class VoiceMicButton extends StatelessWidget {
  final bool isListening;
  final VoidCallback onPressed;

  const VoiceMicButton({
    super.key,
    required this.isListening,
    required this.onPressed,
  });

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return IconButton.filledTonal(
      onPressed: onPressed,
      tooltip: isListening ? 'Stop listening' : 'Speak question',
      style: IconButton.styleFrom(
        backgroundColor: isListening ? scheme.errorContainer : scheme.secondaryContainer,
        foregroundColor: isListening ? scheme.onErrorContainer : scheme.onSecondaryContainer,
      ),
      icon: Icon(isListening ? Icons.stop_rounded : Icons.mic_rounded),
    );
  }
}
