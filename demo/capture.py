#!/usr/bin/env python3
"""Render and check the actual dashboard using fictional, network-isolated fixtures."""
import argparse
import json
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright
from serve import demo_server

ROOT = Path(__file__).resolve().parents[1]


def capture(output, executable=None):
    with demo_server() as origin, sync_playwright() as playwright:
        options = {'headless': True}
        if executable:
            options['executable_path'] = executable
        browser = playwright.chromium.launch(**options)
        context = browser.new_context(viewport={'width': 1920, 'height': 1080}, device_scale_factor=1)
        errors, blocked = [], []

        def allow_local(route):
            url = route.request.url
            if urlsplit(url).netloc == urlsplit(origin).netloc or url.startswith('data:'):
                route.continue_()
            else:
                blocked.append(urlsplit(url).hostname)
                route.abort()

        context.route('**/*', allow_local)
        page = context.new_page()
        page.on('pageerror', lambda error: errors.append(str(error)))
        try:
            page.goto(origin + '/demo/', wait_until='networkidle')
            page.wait_for_function("document.getElementById('reminderCount').textContent === '4 open'")
            assert not errors, errors
            assert not blocked, 'The demo attempted a non-local request'
            assert 'fictional' in page.locator('.demo-note').inner_text().lower()
            assert page.locator('.origin.running').count() == 2
            assert page.locator('.signal-flow i').count() >= 4
            assert page.locator('.story-thumbnail').count() == 4
            assert page.locator('.stat').count() == 4
            assert page.locator('.reminder-row').count() == 4
            assert page.locator('.headline').count() == 4
            assert page.locator('.usage-bar').count() == 1
            assert '82% left' in page.locator('#codexPreview').inner_text()
            assert page.evaluate("document.querySelector('.usage-bar').getBoundingClientRect().right < document.getElementById('newsPanel').getBoundingClientRect().left")
            assert page.evaluate('document.documentElement.scrollHeight <= innerHeight && document.documentElement.scrollWidth <= innerWidth')
            assert page.locator('.reminder-row .priority').all_text_contents() == ['1', '2', '3', '4']
            assert page.locator('.portfolio-value').inner_text() == '$10,342.75'
            assert page.locator('.portfolio-pending strong').inner_text() == '3'
            assert page.locator('.portfolio-executed strong').inner_text() == '12'
            page.locator('#portfolioButton').click()
            assert '+$342.75' in page.locator('#overlayContent').inner_text()
            page.evaluate("window.halKey('back')")
            page.locator('#workButton').click()
            assert page.locator('.work-day').count() == 7
            page.evaluate("window.halKey('back')")
            page.locator('#remindersButton').click()
            assert 'Review the project roadmap' in page.locator('.reminder-file').inner_text()
            page.evaluate("window.halKey('back'); document.getElementById('firstApp').focus(); window.halKey('right')")
            assert page.evaluate("document.activeElement.dataset.package === 'com.google.android.youtube.tv'")
            page.evaluate("window.halKey('ok')")
            assert page.evaluate("window.TV_DEMO_LAST_ACTION === 'com.google.android.youtube.tv'")
            page.evaluate('window.receiveNetworkError()')
            assert page.locator('#linkBadge').inner_text() == 'Server saved'
            assert page.locator('#clockTime').inner_text() != '--:--'
            page.evaluate('window.TV_DEMO.publish()')
            assert page.locator('#linkBadge').inner_text() == 'Server online'
            # Freeze the demo clock before reloading so a slow browser cannot
            # skip past the short firing pulses while taking the screenshot.
            page.clock.install(time='2026-01-14T14:41:50Z')
            page.clock.pause_at('2026-01-14T14:42:00Z')
            page.reload(wait_until='networkidle')
            page.wait_for_function("document.querySelectorAll('.origin.running').length===2")
            page.evaluate('document.fonts.ready')
            page.clock.run_for(800)
            # Add a second burst to the five routes in the opening demo scene.
            page.evaluate('''() => {
                document.activeElement.blur();
                const routes = [
                    ['HAL', 'Server', 'Memory'],
                    ['HAL', 'Server', 'Discord'],
                    ['Codex', 'Laptop', 'Productivity'],
                    ['HAL', 'Desktop', 'Development'],
                    ['Codex', 'Desktop', 'Infrastructure']
                ];
                const signals = routes.map(([agent, device, tool]) =>
                    ({agent, device, tool, at: Date.now() / 1000 + 0.8}));
                window.receiveActivity(JSON.stringify({running: ['HAL', 'Codex'], signals}));
            }''')
            page.clock.run_for(304)
            assert page.locator('.signal-flow').count() == 9
            page.evaluate('''() => {
                for (const dot of document.querySelectorAll('.signal-flow i')) {
                    for (const motion of dot.getAnimations()) {
                        motion.pause();
                        motion.currentTime = 1800;
                    }
                }
            }''')
            assert not errors, errors
            assert not blocked, 'The demo attempted a non-local request'
            output.parent.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(output), full_page=False, animations='allow')
            result = {'viewport': '1920x1080', 'fictional_data_only': True,
                      'external_requests': len(blocked), 'javascript_errors': len(errors),
                      'checks': ['layout', 'widgets', 'activity flow', 'weekly bar', 'paper portfolio', 'week view', 'reminder details',
                                 'remote navigation', 'app bridge', 'offline cache', 'recovery'],
                      'screenshot': str(output.relative_to(ROOT))}
            print(json.dumps(result))
            return result
        finally:
            context.close()
            browser.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--chromium', help='Optional installed Chromium/Chrome executable')
    parser.add_argument('--output', type=Path, default=ROOT / 'docs/images/demo-dashboard.png')
    args = parser.parse_args()
    capture(args.output.resolve(), args.chromium)
