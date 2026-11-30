# Datashop Toolbox Tutorials

These tutorials will provide concise walk-through
instructions to teach you the main uses
of the Datashop Toolbox.

## Datashop Toolbox Installation

### Installing Using Pip

=== "Windows"

    ```powershell
    C:\> python -m pip install 
    ```

=== "Linux and macOS"

    ```bash
    $ python3 -m pip install
    ```

### Installing with UV

**uv** is a highly efficient and powerful Python project and package manager.

> Please refer to [Installing uv](
    https://docs.astral.sh/uv/getting-started/installation/)
> if the **uv** tool is not currently installed.

In a shell (e.g. terminal or console window), navigate to the folder
(create it if necessary) where the virtual environment will be created then
activate the vitrual environment.

=== "Windows"

    ```powershell
    (venv) PS C:\dfo-mpo\test>
    ```

    In the following images, the virtual environment was 
    named `test`.

    ### Windows PowerShell
    ![PowerShell console output](
        img/datashop_toolbox_installation.png)
    ![PowerShell console output continued](
        img/datashop_toolbox_installation2.png)

    ```powershell
    (venv) PS C:\dfo-mpo\test> uv pip freeze > requirements.txt 
    (venv) PS C:\dfo-mpo\test> uv add -r requirements.txt
    Resolved 58 packages in 2.47s
    Checked 57 packages in 80ms
    ```
    
=== "Linux and macOS"

    ```bash
    (venv) $ 
    ```
