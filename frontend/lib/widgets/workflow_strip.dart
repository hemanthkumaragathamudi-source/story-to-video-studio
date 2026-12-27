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
    this.subtitleCount = 0,
    this.onStepTap,
  });

  final StudioProject project;
  final Color surfaceColor;
  final Color borderColor;
  final Color inkColor;
  final Color mutedColor;
  final int subtitleCount;
  final void Function(String step)? onStepTap;

  @override
  Widget build(BuildContext context) {
    final hasUploads =
        project.uploads.isNotEmpty || project.lastSplitFilename != null;
    final hasChars = project.characters.isNotEmpty;
    final totalScenes = project.scenes.length;
    final hasScenes = totalScenes > 0;
    final audioCount =
        project.scenes.where((s) => s.audioFilename != null).length;
    final clipCount = project.scenes
        .where((s) => s.clipFilename != null && !s.clipStale)
        .length;
    final hasSubs = subtitleCount > 0 || project.subtitleMode != 'none';
    final hasExport = project.finalVideoFilename != null && !project.exportStale;

    final steps = <(String, String, bool)>[
      ('Project', 'Project', true),
      ('Import', 'Import', hasUploads),
      ('Characters', 'Characters (${project.characters.length})', hasChars),
      ('Scenes', 'Scenes ($totalScenes)', hasScenes),
      (
        'Audio',
        hasScenes ? 'Audio ($audioCount/$totalScenes)' : 'Audio',
        hasScenes && audioCount == totalScenes,
      ),
      (
        'Render',
        hasScenes ? 'Render ($clipCount/$totalScenes)' : 'Render',
        hasScenes && clipCount == totalScenes,
      ),
      ('Subtitles', subtitleCount > 0 ? 'Subtitles ($subtitleCount)' : 'Subtitles', hasSubs),
      ('Export', 'Export', hasExport),
    ];

    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
      decoration: BoxDecoration(
        color: surfaceColor,
        border: Border.all(color: borderColor),
        borderRadius: BorderRadius.circular(6),
      ),
      child: Wrap(
        spacing: 8,
        runSpacing: 6,
        crossAxisAlignment: WrapCrossAlignment.center,
        children: <Widget>[
          for (var i = 0; i < steps.length; i++) ...<Widget>[
            InkWell(
              onTap: onStepTap == null ? null : () => onStepTap!(steps[i].$1),
              borderRadius: BorderRadius.circular(4),
              child: Padding(
                padding: const EdgeInsets.symmetric(horizontal: 2, vertical: 2),
                child: Row(
                  mainAxisSize: MainAxisSize.min,
                  children: <Widget>[
                    Icon(
                      steps[i].$3
                          ? Icons.check_circle
                          : Icons.radio_button_unchecked,
                      size: 14,
                      color: steps[i].$3 ? inkColor : mutedColor,
                    ),
                    const SizedBox(width: 4),
                    Text(
                      steps[i].$2,
                      style: TextStyle(
                        fontSize: 11,
                        fontWeight:
                            steps[i].$3 ? FontWeight.w700 : FontWeight.w500,
                        color: steps[i].$3 ? inkColor : mutedColor,
                      ),
                    ),
                  ],
                ),
              ),
            ),
            if (i < steps.length - 1)
              Icon(Icons.chevron_right, size: 13, color: mutedColor),
          ],
        ],
      ),
    );
  }
}
