import 'package:flutter/material.dart';

import '../models.dart';

class WorkflowStrip extends StatelessWidget {
  const WorkflowStrip({
    super.key,
    required this.project,
    required this.surfaceColor,
    required this.borderColor,
    required this.inkColor,
    required this.mutedColor,
  });

  final StudioProject project;
  final Color surfaceColor;
  final Color borderColor;
  final Color inkColor;
  final Color mutedColor;

  @override
  Widget build(BuildContext context) {
    final hasUploads = project.uploads.isNotEmpty || project.lastSplitFilename != null;
    final hasChars = project.characters.isNotEmpty;
    final hasScenes = project.scenes.isNotEmpty;
    final hasAudio = project.scenes.isNotEmpty &&
        project.scenes.any((s) => s.audioFilename != null);
    final hasClips = project.scenes.isNotEmpty &&
        project.scenes.any((s) => s.clipFilename != null && !s.clipStale);
    final hasExport = project.finalVideoFilename != null && !project.exportStale;

    final steps = <(String, bool)>[
      ('Project', true),
      ('Import', hasUploads),
      ('Characters', hasChars),
      ('Scenes', hasScenes),
      ('Audio', hasAudio),
      ('Render', hasClips),
      ('Export', hasExport),
    ];

    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
      decoration: BoxDecoration(
        color: surfaceColor,
        border: Border.all(color: borderColor),
        borderRadius: BorderRadius.circular(6),
      ),
      child: Wrap(
        spacing: 10,
        runSpacing: 6,
        crossAxisAlignment: WrapCrossAlignment.center,
        children: <Widget>[
          for (var i = 0; i < steps.length; i++) ...<Widget>[
            Row(
              mainAxisSize: MainAxisSize.min,
              children: <Widget>[
                Icon(
                  steps[i].$2 ? Icons.check_circle : Icons.radio_button_unchecked,
                  size: 14,
                  color: steps[i].$2 ? inkColor : mutedColor,
                ),
                const SizedBox(width: 5),
                Text(
                  steps[i].$1,
                  style: TextStyle(
                    fontSize: 11,
                    fontWeight: steps[i].$2 ? FontWeight.w700 : FontWeight.w500,
                    color: steps[i].$2 ? inkColor : mutedColor,
                  ),
                ),
              ],
            ),
            if (i < steps.length - 1)
              Icon(Icons.chevron_right, size: 14, color: mutedColor),
          ],
        ],
      ),
    );
  }
}
