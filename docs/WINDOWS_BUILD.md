# Build the Windows application

The desktop app runs directly from Python. To build the distributable folder:

1. Open PowerShell in the project folder.
2. Install the optional packaging dependency into the active environment:

   ```powershell
   .\.venv\Scripts\python.exe -m pip install -e ".[build]"
   ```

3. Run the build script:

   ```powershell
   .\build_windows.ps1
   ```

The executable and its required files are placed in
`dist\OfflinePDFQuiz\OfflinePDFQuiz.exe`. Keep the whole `OfflinePDFQuiz`
folder together when copying or distributing the app. User data is stored
separately in local application data and is not included in the executable
folder.

The packaging command uses PyInstaller's one-folder mode so missing runtime
files can be diagnosed and the executable starts without unpacking a large
single-file bundle. Test the built application on a clean Windows account
before sharing it.
