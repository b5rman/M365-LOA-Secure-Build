    def test_redirected_unicode_from_fresh_windows_console(self):
        literal='r\u00e9sum\u00e9 \u6771\u4eac'
        startup=subprocess.STARTUPINFO()
        startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow=subprocess.SW_HIDE
        run=subprocess.run([str(self.exe),'-PriorReportPath',literal],cwd=self.cwd,
            text=True,encoding='utf-8',capture_output=True,timeout=45,
            creationflags=subprocess.CREATE_NEW_CONSOLE,startupinfo=startup)
        data=self.result(run)
        self.assertEqual(data['Prior'],literal)
        self.assert_clean(data)

