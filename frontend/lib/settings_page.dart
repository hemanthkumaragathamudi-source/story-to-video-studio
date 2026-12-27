import 'dart:async';

import 'package:flutter/material.dart';

import 'api_client.dart';
import 'services/api_key_storage.dart';
import 'widgets/confirm_dialog.dart';
import 'widgets/provider_health_panel.dart';

class _SettingsColors {
  const _SettingsColors({
    required this.bg,
    required this.surface,
    required this.subtle,
    required this.border,
    required this.borderStrong,
    required this.ink,
    required this.inkSecondary,
    required this.inkMuted,
    required this.inverseInk,
  });

  final Color bg;
  final Color surface;
  final Color subtle;
  final Color border;
  final Color borderStrong;
  final Color ink;
  final Color inkSecondary;
  final Color inkMuted;
  final Color inverseInk;

  static _SettingsColors of(BuildContext context) {
    final isDark = Theme.of(context).brightness == Brightness.dark;
    if (isDark) {
      return const _SettingsColors(
        bg: Color(0xFF0A0A0A),
        surface: Color(0xFF141414),
        subtle: Color(0xFF1F1F1F),
        border: Color(0xFF2B2B2B),
        borderStrong: Color(0xFFE5E5E5),
        ink: Color(0xFFF5F5F5),
        inkSecondary: Color(0xFFB5B5B5),
        inkMuted: Color(0xFF7D7D7D),
        inverseInk: Color(0xFF0A0A0A),
      );
    }
    return const _SettingsColors(
      bg: Color(0xFFF7F7F7),
      surface: Color(0xFFFFFFFF),
      subtle: Color(0xFFF0F0F0),
      border: Color(0xFFE0E0E0),
      borderStrong: Color(0xFF1A1A1A),
      ink: Color(0xFF0A0A0A),
      inkSecondary: Color(0xFF595959),
      inkMuted: Color(0xFF8C8C8C),
      inverseInk: Color(0xFFFFFFFF),
    );
  }
}

class SettingsPage extends StatefulWidget {
  const SettingsPage({
    super.key,
    required this.themeMode,
    required this.onThemeModeChanged,
    this.apiKeyStorage,
  });

  final ThemeMode themeMode;
  final ValueChanged<ThemeMode> onThemeModeChanged;
  final ApiKeyStorage? apiKeyStorage;

  @override
  State<SettingsPage> createState() => _SettingsPageState();
}

class _SettingsPageState extends State<SettingsPage> {
  late final ApiKeyStorage _keyStorage;
  late ThemeMode _selectedThemeMode;

  final Map<ApiKeyProvider, TextEditingController> _keyControllers =
      <ApiKeyProvider, TextEditingController>{
    for (final provider in ApiKeyProvider.values)
      provider: TextEditingController(),
  };
  final Map<ApiKeyProvider, bool> _keyVisible = <ApiKeyProvider, bool>{
    for (final provider in ApiKeyProvider.values) provider: false,
  };

  bool _loadingKeys = true;
  bool _savingKeys = false;
  String? _keysFeedback;
  String? _keysError;
  Timer? _feedbackTimer;
  Map<ApiKeyProvider, String> _savedSnapshot = <ApiKeyProvider, String>{};

  bool get _hasUnsavedChanges {
    if (_loadingKeys) {
      return false;
    }
    for (final provider in ApiKeyProvider.values) {
      if (_keyControllers[provider]!.text != (_savedSnapshot[provider] ?? '')) {
        return true;
      }
    }
    return false;
  }

  @override
  void initState() {
    super.initState();
    _selectedThemeMode = widget.themeMode;
    _keyStorage = widget.apiKeyStorage ?? ApiKeyStorage();
    for (final controller in _keyControllers.values) {
      controller.addListener(() => setState(() {}));
    }
    _loadApiKeys();
  }

  @override
  void dispose() {
    _feedbackTimer?.cancel();
    for (final controller in _keyControllers.values) {
      controller.dispose();
    }
    super.dispose();
  }

  void _showFeedback(String message) {
    _feedbackTimer?.cancel();
    setState(() {
      _keysFeedback = message;
      _keysError = null;
    });
    _feedbackTimer = Timer(const Duration(seconds: 3), () {
      if (!mounted) {
        return;
      }
      setState(() {
        _keysFeedback = null;
      });
    });
  }

  Future<void> _loadApiKeys() async {
    try {
      final stored = await _keyStorage.loadAll();
      if (!mounted) {
        return;
      }
      setState(() {
        for (final provider in ApiKeyProvider.values) {
          final val = stored[provider] ?? '';
          _keyControllers[provider]!.text = val;
          _savedSnapshot[provider] = val;
        }
        _loadingKeys = false;
        _keysError = null;
      });
    } catch (_) {
      if (!mounted) {
        return;
      }
      setState(() {
        _loadingKeys = false;
        _keysError = 'Unable to load saved keys from secure storage.';
      });
    }
  }

  Future<void> _saveApiKeys() async {
    if (_savingKeys) {
      return;
    }
    setState(() {
      _savingKeys = true;
      _keysError = null;
      _keysFeedback = null;
    });
    try {
      final values = <ApiKeyProvider, String>{
        for (final provider in ApiKeyProvider.values)
          provider: _keyControllers[provider]!.text,
      };
      await _keyStorage.saveAll(values);
      if (!mounted) {
        return;
      }
      setState(() {
        _savedSnapshot = Map<ApiKeyProvider, String>.from(values);
        _savingKeys = false;
      });
      _showFeedback('Keys saved locally.');
    } catch (_) {
      if (!mounted) {
        return;
      }
      setState(() {
        _savingKeys = false;
        _keysError = 'Unable to save keys to secure storage.';
      });
    }
  }

  Future<void> _clearApiKey(ApiKeyProvider provider) async {
    if (_savingKeys) {
      return;
    }
    setState(() {
      _savingKeys = true;
      _keysError = null;
      _keysFeedback = null;
    });
    try {
      await _keyStorage.clearKey(provider);
      if (!mounted) {
        return;
      }
      _keyControllers[provider]!.clear();
      setState(() {
        _savedSnapshot[provider] = '';
        _keyVisible[provider] = false;
        _savingKeys = false;
      });
      _showFeedback('${provider.label} cleared.');
    } catch (_) {
      if (!mounted) {
        return;
      }
      setState(() {
        _savingKeys = false;
        _keysError = 'Unable to clear ${provider.label}.';
      });
    }
  }

  void _selectThemeMode(ThemeMode mode) {
    if (_selectedThemeMode == mode) {
      return;
    }
    setState(() {
      _selectedThemeMode = mode;
    });
    widget.onThemeModeChanged(mode);
  }

  @override
  Widget build(BuildContext context) {
    final c = _SettingsColors.of(context);

    return PopScope(
      canPop: !_hasUnsavedChanges,
      onPopInvokedWithResult: (didPop, _) async {
        if (didPop) {
          return;
        }
        final discard = await showConfirmDialog(
          context,
          title: 'Unsaved API Key Changes',
          message:
              'You have unsaved changes to your API keys. Leave without saving?',
          confirmLabel: 'Discard',
          cancelLabel: 'Stay',
        );
        if (discard && context.mounted) {
          Navigator.of(context).pop();
        }
      },
      child: Scaffold(
        backgroundColor: c.bg,
        body: Column(
          children: <Widget>[
            _buildHeader(c),
            Divider(height: 1, thickness: 1, color: c.border),
            Expanded(
              child: SingleChildScrollView(
                padding: const EdgeInsets.all(28),
                child: Center(
                  child: ConstrainedBox(
                    constraints: const BoxConstraints(maxWidth: 760),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: <Widget>[
                        _buildAppearanceCard(c),
                        const SizedBox(height: 20),
                        _buildApiKeysCard(c),
                        const SizedBox(height: 20),
                        ProviderHealthPanel(
                          api: StudioApiClient(),
                          keyValues: <ApiKeyProvider, String>{
                            for (final provider in ApiKeyProvider.values)
                              provider: _keyControllers[provider]!.text,
                          },
                          surfaceColor: c.surface,
                          subtleColor: c.subtle,
                          borderColor: c.border,
                          inkColor: c.ink,
                          secondaryColor: c.inkSecondary,
                          mutedColor: c.inkMuted,
                        ),
                      ],
                    ),
                  ),
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _buildHeader(_SettingsColors c) {
    return Container(
      height: 64,
      color: c.surface,
      padding: const EdgeInsets.symmetric(horizontal: 16),
      child: Row(
        children: <Widget>[
          IconButton(
            tooltip: 'Back to dashboard',
            onPressed: () => Navigator.of(context).maybePop(),
            icon: const Icon(Icons.arrow_back, size: 20),
            color: c.ink,
          ),
          const SizedBox(width: 8),
          Column(
            mainAxisAlignment: MainAxisAlignment.center,
            crossAxisAlignment: CrossAxisAlignment.start,
            children: <Widget>[
              Text(
                'SETTINGS',
                style: TextStyle(
                  color: c.ink,
                  fontSize: 13,
                  fontWeight: FontWeight.w700,
                  letterSpacing: 1.4,
                ),
              ),
              Text(
                'Appearance & Optional BYOK API Keys',
                style: TextStyle(
                  color: c.inkMuted,
                  fontSize: 11,
                ),
              ),
            ],
          ),
        ],
      ),
    );
  }

  Widget _buildAppearanceCard(_SettingsColors c) {
    return Container(
      padding: const EdgeInsets.all(20),
      decoration: BoxDecoration(
        color: c.surface,
        border: Border.all(color: c.border),
        borderRadius: BorderRadius.circular(6),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Row(
            children: <Widget>[
              Icon(Icons.contrast_outlined, size: 16, color: c.inkSecondary),
              const SizedBox(width: 8),
              Text(
                'APPEARANCE',
                style: TextStyle(
                  fontSize: 11,
                  fontWeight: FontWeight.w700,
                  letterSpacing: 1.2,
                  color: c.inkSecondary,
                ),
              ),
            ],
          ),
          const SizedBox(height: 6),
          Text(
            'Switch between dark and light monochrome workspace themes.',
            style: TextStyle(fontSize: 12, color: c.inkMuted),
          ),
          const SizedBox(height: 16),
          Row(
            children: <Widget>[
              Expanded(
                child: _buildThemeOption(
                  c: c,
                  mode: ThemeMode.dark,
                  icon: Icons.dark_mode_outlined,
                  title: 'Dark Monochrome',
                  subtitle: 'Black canvas with crisp white accents',
                ),
              ),
              const SizedBox(width: 12),
              Expanded(
                child: _buildThemeOption(
                  c: c,
                  mode: ThemeMode.light,
                  icon: Icons.light_mode_outlined,
                  title: 'Light Monochrome',
                  subtitle: 'Bright canvas with high-contrast ink',
                ),
              ),
            ],
          ),
        ],
      ),
    );
  }

  Widget _buildThemeOption({
    required _SettingsColors c,
    required ThemeMode mode,
    required IconData icon,
    required String title,
    required String subtitle,
  }) {
    final isSelected = _selectedThemeMode == mode;
    return InkWell(
      onTap: () => _selectThemeMode(mode),
      borderRadius: BorderRadius.circular(6),
      child: Container(
        padding: const EdgeInsets.all(14),
        decoration: BoxDecoration(
          color: isSelected ? c.ink : c.bg,
          border: Border.all(
            color: isSelected ? c.ink : c.border,
            width: isSelected ? 1.4 : 1,
          ),
          borderRadius: BorderRadius.circular(6),
        ),
        child: Row(
          children: <Widget>[
            Icon(
              icon,
              size: 18,
              color: isSelected ? c.inverseInk : c.ink,
            ),
            const SizedBox(width: 12),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: <Widget>[
                  Text(
                    title,
                    style: TextStyle(
                      fontSize: 13,
                      fontWeight: FontWeight.w700,
                      color: isSelected ? c.inverseInk : c.ink,
                    ),
                  ),
                  const SizedBox(height: 2),
                  Text(
                    subtitle,
                    style: TextStyle(
                      fontSize: 11,
                      color: isSelected
                          ? c.inverseInk.withAlpha(190)
                          : c.inkMuted,
                    ),
                  ),
                ],
              ),
            ),
            if (isSelected)
              Icon(
                Icons.check_rounded,
                size: 18,
                color: c.inverseInk,
              ),
          ],
        ),
      ),
    );
  }

  Widget _buildApiKeysCard(_SettingsColors c) {
    final configuredCount = _keyControllers.values
        .where((controller) => controller.text.trim().isNotEmpty)
        .length;
    final activeNames = <String>[
      if ((_keyControllers[ApiKeyProvider.gemini]?.text.trim() ?? '').isNotEmpty)
        'Gemini',
      if ((_keyControllers[ApiKeyProvider.groq]?.text.trim() ?? '').isNotEmpty)
        'Groq',
      if ((_keyControllers[ApiKeyProvider.runway]?.text.trim() ?? '').isNotEmpty)
        'Runway',
      if ((_keyControllers[ApiKeyProvider.elevenLabs]?.text.trim() ?? '')
          .isNotEmpty)
        'ElevenLabs',
    ];
    final statusText = activeNames.isEmpty
        ? 'Running in Free / Mock mode'
        : 'Active AI keys: ${activeNames.join(', ')}';

    return Container(
      padding: const EdgeInsets.all(20),
      decoration: BoxDecoration(
        color: c.surface,
        border: Border.all(color: c.border),
        borderRadius: BorderRadius.circular(6),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: <Widget>[
          Row(
            children: <Widget>[
              Icon(Icons.key_outlined, size: 16, color: c.inkSecondary),
              const SizedBox(width: 8),
              Text(
                'API KEYS (BYOK — OPTIONAL)',
                style: TextStyle(
                  fontSize: 11,
                  fontWeight: FontWeight.w700,
                  letterSpacing: 1.2,
                  color: c.inkSecondary,
                ),
              ),
              const Spacer(),
              Text(
                '$configuredCount / ${ApiKeyProvider.values.length} set',
                style: TextStyle(
                  fontSize: 11,
                  fontFamily: 'monospace',
                  color: c.inkMuted,
                ),
              ),
            ],
          ),
          const SizedBox(height: 6),
          Text(
            'Keys are encrypted locally in Windows Credential Manager and sent only as per-request headers. Leave empty to stay in Free / Mock mode.',
            style: TextStyle(fontSize: 12, color: c.inkMuted),
          ),
          const SizedBox(height: 8),
          Text(
            statusText,
            style: TextStyle(
              fontSize: 11,
              fontFamily: 'monospace',
              fontWeight: FontWeight.w600,
              color: activeNames.isEmpty ? c.inkMuted : c.ink,
            ),
          ),
          const SizedBox(height: 16),
          if (_loadingKeys)
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 12),
              child: LinearProgressIndicator(
                minHeight: 2,
                color: c.ink,
                backgroundColor: c.subtle,
              ),
            )
          else ...<Widget>[
            for (var i = 0; i < ApiKeyProvider.values.length; i++) ...<Widget>[
              _buildApiKeyRow(c, ApiKeyProvider.values[i]),
              if (i < ApiKeyProvider.values.length - 1)
                const SizedBox(height: 10),
            ],
            const SizedBox(height: 16),
            Row(
              children: <Widget>[
                FilledButton.icon(
                  onPressed: _savingKeys ? null : _saveApiKeys,
                  icon: _savingKeys
                      ? SizedBox(
                          width: 14,
                          height: 14,
                          child: CircularProgressIndicator(
                            strokeWidth: 2,
                            color: c.inverseInk,
                          ),
                        )
                      : const Icon(Icons.save_outlined, size: 16),
                  label: Text(_savingKeys ? 'Saving...' : 'Save Keys'),
                ),
                const SizedBox(width: 12),
                if (_keysFeedback != null)
                  Row(
                    mainAxisSize: MainAxisSize.min,
                    children: <Widget>[
                      Icon(Icons.check_rounded, size: 15, color: c.ink),
                      const SizedBox(width: 4),
                      Text(
                        _keysFeedback!,
                        style: TextStyle(
                          fontSize: 12,
                          fontWeight: FontWeight.w600,
                          color: c.ink,
                        ),
                      ),
                    ],
                  )
                else if (_keysError != null)
                  Expanded(
                    child: Text(
                      _keysError!,
                      overflow: TextOverflow.ellipsis,
                      style: TextStyle(
                        fontSize: 12,
                        fontWeight: FontWeight.w600,
                        color: c.ink,
                      ),
                    ),
                  ),
              ],
            ),
          ],
        ],
      ),
    );
  }

  Widget _buildApiKeyRow(_SettingsColors c, ApiKeyProvider provider) {
    final controller = _keyControllers[provider]!;
    final isVisible = _keyVisible[provider] ?? false;
    final hasValue = controller.text.isNotEmpty;

    return Row(
      children: <Widget>[
        SizedBox(
          width: 148,
          child: Text(
            provider.label,
            style: TextStyle(
              fontSize: 12,
              fontWeight: FontWeight.w600,
              color: c.ink,
            ),
          ),
        ),
        const SizedBox(width: 12),
        Expanded(
          child: TextField(
            controller: controller,
            obscureText: !isVisible,
            enableSuggestions: false,
            autocorrect: false,
            enabled: !_savingKeys,
            style: TextStyle(
              fontSize: 12,
              fontFamily: 'monospace',
              color: c.ink,
            ),
            decoration: InputDecoration(
              hintText: 'Not configured',
              suffixIcon: Row(
                mainAxisSize: MainAxisSize.min,
                children: <Widget>[
                  IconButton(
                    tooltip: isVisible ? 'Hide key' : 'Show key',
                    onPressed: () {
                      setState(() {
                        _keyVisible[provider] = !isVisible;
                      });
                    },
                    icon: Icon(
                      isVisible
                          ? Icons.visibility_off_outlined
                          : Icons.visibility_outlined,
                      size: 16,
                      color: c.inkSecondary,
                    ),
                  ),
                  IconButton(
                    tooltip: 'Clear ${provider.label}',
                    onPressed: (!hasValue || _savingKeys)
                        ? null
                        : () => _clearApiKey(provider),
                    icon: Icon(
                      Icons.close_rounded,
                      size: 16,
                      color: hasValue ? c.ink : c.inkMuted,
                    ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ],
    );
  }
}
